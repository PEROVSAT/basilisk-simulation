"""Qualify flight telemetry; no simulation or parameter fitting is performed.

python -m experiments.flight_validation.quetzal1.run
python -m experiments.flight_validation.quetzal1.run --cached
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from .fetch_sources import fetch, ROOT

GYRO = ['gyro_X', 'gyro_Y', 'gyro_Z']
MAG = ['mag_X', 'mag_Y', 'mag_Z']
EPOCH = pd.Timestamp('2020-04-28T15:20:18Z')
STEP = 200/255
INERTIA = np.array([.001816, .001882, .001621])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare(raw):
    """Flag rather than repair measurements; retain all raw rows for audit."""
    d = raw.copy()
    d['timestamp_utc'] = pd.to_datetime(d.UTC_Timestamp, format='%H:%M:%S - %d/%m/%Y', utc=True, errors='coerce')
    d['days_since_deployment'] = (d.timestamp_utc-EPOCH).dt.total_seconds()/86400
    # Duplicates are identified before adding any derived row-specific flags.
    d['duplicate_record'] = raw.drop(columns='source_row').duplicated()
    time_counts = d.loc[~d.duplicate_record, 'timestamp_utc'].value_counts()
    d['conflicting_timestamp'] = d.timestamp_utc.map(time_counts).fillna(0).gt(1)
    for column in GYRO+MAG+['ADCS_status', 'transmission_flags_ADCS']:
        d[column] = pd.to_numeric(d[column], errors='coerce')
    flags = d.transmission_flags_ADCS
    integer_flags = flags.notna() & np.isfinite(flags) & (flags == np.floor(flags)) & flags.between(0, 255)
    d['imu_communication_ok'] = integer_flags & ((flags.where(integer_flags, 0).astype(int) & 1) == 1) & d.ADCS_status.eq(83)
    d['gyro_finite'] = np.isfinite(d[GYRO]).all(axis=1)
    d['gyro_encoding_rail'] = d[GYRO].abs().ge(100-STEP/2).any(axis=1)
    d['gyro_usable'] = (d.timestamp_utc.notna() & ~d.duplicate_record & ~d.conflicting_timestamp
                        & d.imu_communication_ok & d.gyro_finite & ~d.gyro_encoding_rail
                        & d.days_since_deployment.ge(0))
    d['mag_norm_uT'] = np.linalg.norm(d[MAG], axis=1)
    d['mag_near_zero'] = d.mag_norm_uT.lt(1.)
    d['mag_candidate'] = d.imu_communication_ok & np.isfinite(d[MAG]).all(axis=1) & ~d.mag_near_zero
    d['omega_norm_deg_s'] = np.linalg.norm(d[GYRO], axis=1)
    rates = np.deg2rad(d[GYRO].to_numpy())
    d['energy_proxy_J'] = .5*np.sum(INERTIA*rates**2, axis=1)
    # Conservative +/- one telemetry step, NOT a full physical confidence interval.
    low = np.maximum(d[GYRO].abs().to_numpy()-STEP, 0)
    high = d[GYRO].abs().to_numpy()+STEP
    d['energy_quantization_lower_J'] = .5*np.sum(INERTIA*np.deg2rad(low)**2, axis=1)
    d['energy_quantization_upper_J'] = .5*np.sum(INERTIA*np.deg2rad(high)**2, axis=1)
    return d.sort_values(['timestamp_utc', 'source_row']).reset_index(drop=True)


def daily_summary(early):
    result = []
    for day in range(14):
        all_rows = early[early.days_since_deployment.between(day, day+1, inclusive='left')]
        valid = all_rows[all_rows.gyro_usable]
        row = dict(day_start=day, received_rows=len(all_rows), usable_gyro_rows=len(valid),
                   candidate_mag_rows=int(all_rows.mag_candidate.sum()))
        for axis in GYRO+['omega_norm_deg_s','energy_proxy_J']:
            values = valid[axis]
            for name, value in [('min',values.min()),('max',values.max()),('median',values.median()),
                                ('p05',values.quantile(.05)),('p95',values.quantile(.95)),
                                ('rms',np.sqrt(np.mean(values**2)))]:
                row[f'{axis}_{name}'] = float(value) if len(values) else None
        result.append(row)
    return pd.DataFrame(result)


def summarize(d, early):
    good = early[early.gyro_usable]
    gaps = good.timestamp_utc.diff().dt.total_seconds()
    largest_index = gaps.idxmax()
    previous_index = good.index[good.index.get_loc(largest_index)-1]
    g = d.loc[d.gyro_finite, GYRO].to_numpy()
    grid_error = np.abs(g-(np.rint((g+100)/STEP)*STEP-100))
    windows = {}
    for label, start, end in [('first_day',0,1),('day_6_to_7',6,7),('second_week',7,14)]:
        w = good[good.days_since_deployment.between(start,end,inclusive='left')]
        windows[label] = dict(n=len(w), minimum=w[GYRO].min().to_dict(), maximum=w[GYRO].max().to_dict(),
                             median=w[GYRO].median().to_dict(), median_speed_deg_s=float(w.omega_norm_deg_s.median()),
                             median_energy_proxy_J=float(w.energy_proxy_J.median()))
    norm_eci = np.linalg.norm(d[['x_eci','y_eci','z_eci']],axis=1)
    norm_ecef = np.linalg.norm(d[['x_ecef','y_ecef','z_ecef']],axis=1)
    return dict(total_rows=len(d), first_utc=d.timestamp_utc.min().isoformat(), last_utc=d.timestamp_utc.max().isoformat(),
                invalid_timestamps=int(d.timestamp_utc.isna().sum()), duplicate_records=int(d.duplicate_record.sum()),
                conflicting_timestamps=int(d.conflicting_timestamp.sum()), early_rows=len(early), early_usable_gyro=len(good),
                early_near_zero_mag=int(early.mag_near_zero.sum()), early_near_zero_mag_fraction=float(early.mag_near_zero.mean()),
                early_missing_gyro=int((~early.gyro_finite).sum()), early_rail_rows=int(early.gyro_encoding_rail.sum()),
                first_observation_delay_seconds=float((d.timestamp_utc.min()-EPOCH).total_seconds()),
                early_gap_seconds=dict(median=float(gaps.median()),p90=float(gaps.quantile(.9)),maximum=float(gaps.max())),
                largest_early_gap=dict(start=good.loc[previous_index,'timestamp_utc'].isoformat(),end=good.loc[largest_index,'timestamp_utc'].isoformat()),
                quantization_step_deg_s=STEP,quantization_max_rounding_error_deg_s=float(grid_error.max()),
                off_grid_values=int((grid_error>5.1e-5).sum()), total_gyro_rail_rows=int(d.gyro_encoding_rail.sum()),
                early_status_counts=early.ADCS_status.value_counts().to_dict(),early_flag_counts=early.transmission_flags_ADCS.value_counts().to_dict(),
                early_payload_enable_counts=early.PLD_ENABLE.value_counts().to_dict(),
                ecef_to_eci_position_norm_ratio=[float(np.min(norm_ecef/norm_eci)),float(np.max(norm_ecef/norm_eci))],
                windows=windows)


def plots(early, daily, output):
    os.environ.setdefault('MPLCONFIGDIR', str(output/'.mplconfig'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.size':10, 'axes.spines.top':False, 'axes.spines.right':False})
    colors = ['#236AA0','#C45138','#318269']
    good = early[early.gyro_usable]
    fig, axes = plt.subplots(3,1,figsize=(11,8),sharex=True,layout='constrained')
    for ax, axis, color in zip(axes,GYRO,colors):
        ax.scatter(good.days_since_deployment,good[axis],s=5,alpha=.5,color=color,rasterized=True,label='Received gyro samples')
        x = daily.day_start+.5
        # Separate vertical intervals, not connected curves across reception gaps.
        ax.vlines(x,daily[f'{axis}_min'],daily[f'{axis}_max'],color='#222222',lw=1.1,label='Daily observed min/max')
        ax.scatter(x,daily[f'{axis}_median'],color='#222222',s=18,marker='_',label='Daily median')
        ax.axhline(0,color='gray',lw=.6);ax.set_ylabel(f'{axis[-1]} rate (deg/s)');ax.grid(alpha=.2)
        ax.set_xlim(0,14)
    axes[0].legend(ncol=3,fontsize=8,loc='upper right')
    axes[-1].set_xlabel('Days since deployment: 2020-04-28 15:20:18 UTC')
    fig.suptitle('Quetzal-1 flight detumbling — first 14 days\nArchive gyro axes as supplied; no smoothing or simulation',fontsize=14)
    fig.savefig(output/'detumbling_first14days.png',dpi=170)
    plt.close(fig)
    fig,axes=plt.subplots(3,1,figsize=(11,8),sharex=True,layout='constrained')
    axes[0].bar(daily.day_start+.5,daily.received_rows,width=.85,color='#236AA0',label='Received rows')
    axes[0].bar(daily.day_start+.5,daily.candidate_mag_rows,width=.45,color='#318269',label='Non-near-zero magnetometer')
    axes[0].set_ylabel('Records per deployment day');axes[0].legend(fontsize=8)
    gaps=good.timestamp_utc.diff().dt.total_seconds()/3600
    axes[1].scatter(good.days_since_deployment,gaps,s=9,color='#C45138');axes[1].set_ylabel('Gap before observation (hours)')
    axes[2].scatter(early.days_since_deployment,early.BNO055_temperature,s=4,c=np.where(early.mag_near_zero,'#C45138','#318269'),alpha=.6)
    axes[2].set_ylabel('IMU temperature (°C)');axes[2].set_xlabel('Days since deployment')
    axes[2].text(.01,.93,'Red: |raw magnetic vector| < 1 µT; green: other records',transform=axes[2].transAxes,fontsize=8)
    for ax in axes:ax.grid(alpha=.2);ax.set_xlim(0,14)
    fig.suptitle('Coverage and magnetometer quality\nCommunication success does not establish measurement validity',fontsize=14)
    fig.savefig(output/'coverage_and_quality.png',dpi=170);plt.close(fig)
    fig,axes=plt.subplots(2,1,figsize=(11,6),sharex=True,layout='constrained')
    axes[0].scatter(good.days_since_deployment,good.omega_norm_deg_s,s=5,alpha=.5,color='#236AA0')
    axes[0].set_ylabel('|ω| (deg/s)')
    axes[1].scatter(good.days_since_deployment,good.energy_proxy_J*1e6,s=5,alpha=.5,color='#318269')
    axes[1].set_ylabel('Rotational energy proxy (µJ)');axes[1].set_xlabel('Days since deployment')
    for ax in axes:ax.grid(alpha=.2);ax.set_xlim(0,14)
    fig.suptitle('Observed rotation and energy proxy\nEnergy assumes reported diagonal inertia and matching gyro/body axes',fontsize=13)
    fig.savefig(output/'rate_and_energy.png',dpi=170);plt.close(fig)


def report(summary, daily, output):
    s=summary
    lines=['# Quetzal-1 flight data qualification','',
           '**Milestone: telemetry qualification and benchmark inputs. No flight-matched simulation has been run.**','',
           f"The pinned archive has {s['total_rows']:,} rows from {s['first_utc']} to {s['last_utc']}. "
           f"The first 14 deployment days contain {s['early_rows']:,} rows, including {s['early_usable_gyro']:,} usable gyro records.", '',
           f"First reception is {s['first_observation_delay_seconds']/60:.2f} minutes after the registered deployment. "
           f"The largest early gap is {s['early_gap_seconds']['maximum']/3600:.2f} hours, from {s['largest_early_gap']['start']} to {s['largest_early_gap']['end']}.", '',
           f"Near-zero magnetic vectors occur in {s['early_near_zero_mag']:,} early records ({100*s['early_near_zero_mag_fraction']:.1f}%). "
           'These are separately flagged, not removed from the gyro analysis. All early ADCS communication flags report success. '
           'The 1 µT threshold is a diagnostic screen on uncalibrated measurements; other records are candidates, not certified valid Earth-field vectors.', '',
           f"All gyro values fit a {s['quantization_step_deg_s']:.9f} deg/s grid to the archive's four-decimal rounding tolerance. "
           'Zero is between code levels. No zero-offset correction or interpolation is applied. The published firmware truncates its byte conversion; '+
           'do not interpret ±half a code as a complete measurement uncertainty.', '',
           '![Early rates](detumbling_first14days.png)', '',
           '| Deployment interval | Records | Median speed (deg/s) | X range | Y range | Z range |',
           '| --- | ---: | ---: | --- | --- | --- |']
    for name,w in s['windows'].items():
        spans=[f"{w['minimum'][axis]:.4f} to {w['maximum'][axis]:.4f}" for axis in GYRO]
        lines.append(f"| {name} | {w['n']} | {w['median_speed_deg_s']:.4f} | "+' | '.join(spans)+' |')
    lines += ['', 'Statistics describe received samples, not uniform-time averages or continuously observed bounds.', '',
              '![Coverage](coverage_and_quality.png)', '', '![Energy proxy](rate_and_energy.png)', '',
              '## What is established', '',
              '- The archive captures the early high-rate phase and subsequent lower-rate rotation. The broad detumbling trend is reproduced directly from received telemetry.',
              '- There are no duplicate UTC timestamps or exact duplicate records in this revision. Original Excel row IDs remain in the extracted and flagged CSV files.',
              '- A complete state history cannot be recovered by filling contact gaps. Threshold crossing and settling times require interval bounds and a defined observation policy.',
              '- The reported late Y-axis sign/range in the paper does not directly match this archive: retain the supplied axes and investigate the frame/plot convention instead of flipping Y to force agreement.',
              '- Positions are ground-derived. Their numerical magnitudes imply ECEF metres and ECI kilometres (norm ratio approximately 1000); the dictionary leaves those units unspecified.', '',
              '## Gates before a predictive replay', '',
              '1. Confirm gyro-to-body mapping, onboard sample latency and UTC semantics. The received UTC column is not a demonstrated sensor acquisition timestamp.',
              '2. Establish initial attitude from calibrated magnetic/Sun vectors where possible. Early near-zero magnetic records cannot constrain attitude.',
              '3. Obtain effective installed-rod B-H parameters, initial magnetic-state bounds and dimensioned coupling geometry. Leave them unknown; do not borrow PEROVSAT values.',
              '4. Confirm historical orbit provenance, units and inertial-frame definition; obtain a contemporaneous TLE or equivalent state with traceable epoch.',
              '5. Treat reset-counter changes as intervals containing possible disturbances. PLD_ENABLE=0 does not prove absence of reset-triggered carousel motion.',
              '6. Run native module/convergence verification, then an untuned uncertainty ensemble and held-out comparison. A successful data plot alone does not validate the magnetic model.', '',
              'See [parameter inventory](../PARAMETERS.md), [source manifest](../sources.json), and [reproduction instructions](../README.md).', '',
              'Derived telemetry tables and plots: CC BY-SA 4.0, attributed to the Quetzal-1 CubeSat Team and Universidad del Valle de Guatemala. '
              'Changes: timestamp parsing, quality flags, sampling summaries, derived rate/energy proxies and plots. No source measurements were overwritten.', '']
    (output/'report.md').write_text('\n'.join(lines),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cached',action='store_true',help='reuse extraction only if its recorded SHA256 matches')
    args=parser.parse_args()
    fetch()
    output=ROOT/'output';output.mkdir(exist_ok=True)
    cache=output/'telemetry_extracted.csv';provenance_path=output/'provenance.json'
    if args.cached:
        previous=json.loads(provenance_path.read_text())
        if sha(cache)!=previous['extracted_csv_sha256']:
            raise ValueError('Extraction cache has changed; rerun without --cached')
    else:
        from .inspect_source import extract
        extract()
    raw=pd.read_csv(cache)
    d=prepare(raw)
    early=d[d.days_since_deployment.between(0,14,inclusive='left')].copy()
    daily=daily_summary(early)
    early.to_csv(output/'first14days_flagged.csv',index=False)
    early[early.gyro_usable].to_csv(output/'first14days_gyro.csv',index=False)
    daily.to_csv(output/'daily_summary.csv',index=False)
    event_cols=['CDHS_reset','ADCS_resetS','ADCS_resetH','PLD_ENABLE','CDHS_WDT']
    events=[]
    for col in event_cols:
        for i in np.flatnonzero(early[col].ne(early[col].shift()).to_numpy())[1:]:
            events.append(dict(variable=col,before=early.iloc[i-1][col],after=early.iloc[i][col],
                               interval_start=early.iloc[i-1].timestamp_utc,interval_end=early.iloc[i].timestamp_utc,
                               first_new_source_row=int(early.iloc[i].source_row)))
    pd.DataFrame(events).to_csv(output/'event_intervals.csv',index=False)
    summary=summarize(d,early)
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')
    parameters=json.loads((ROOT/'parameters.json').read_text())
    table=['# Quetzal-1 parameter and uncertainty inventory','','Values are not a calibrated simulation configuration. Null means unavailable, not zero.','',
           '| Parameter | Value | Unit | Provenance status | Source locator | Uncertainty / limitation |',
           '| --- | --- | --- | --- | --- | --- |']
    for p in parameters['parameters']:
        value='UNKNOWN' if p['value'] is None else json.dumps(p['value'],ensure_ascii=False)
        table.append('| '+' | '.join([p['parameter'],value,p['unit'],p['status'],p['source'],p['uncertainty']])+' |')
    sources=json.loads((ROOT/'sources.json').read_text())
    table += ['', f"[Alvarez et al. (2023), Quetzal-1 ADCS]({sources['paper_url']})",'',
              f"[Official deployment registration]({sources['deployment_source']})",'',
              '[Telemetry and variable dictionary](https://github.com/Quetzal-1-CubeSat-Team/quetzal1-telemetry/tree/86b512f52cad6cba850f63cd46f4dbb03ded93c3/telemetry)', '']
    (ROOT/'PARAMETERS.md').write_text('\n'.join(table),encoding='utf-8')
    plots(early,daily,output);report(summary,daily,output)
    provenance=dict(run_utc=datetime.now(timezone.utc).isoformat(),python=sys.version,platform=platform.platform(),
                    numpy=np.__version__,pandas=pd.__version__,dataset_commit=sources['dataset_commit'],
                    extracted_csv_sha256=sha(cache),source_manifest_sha256=sha(ROOT/'sources.json'),
                    script_sha256={p.name:sha(p) for p in ROOT.glob('*.py')},
                    parameters_sha256=sha(ROOT/'parameters.json'),command=sys.argv,
                    scope='Data qualification only; no simulation, parameter fitting, or interpolation through gaps')
    provenance_path.write_text(json.dumps(provenance,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)


if __name__=='__main__':
    main()
