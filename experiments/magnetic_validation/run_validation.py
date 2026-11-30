"""Run from repo root: python -m experiments.magnetic_validation.run_validation.

Reference work always runs. --native adds compiled controlled-field and
RKF45 spacecraft experiments; missing Basilisk is explicitly NOT RUN.
--orbital additionally performs the expensive full-environment convergence run.
"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import unittest
import os
import numpy as np
from tests.magnetic.reference_models.hysteresis_reference import Material, MU0, trajectory, integral, cycle_loss
from tests.magnetic.reference_models.dipole_reference import body_dcm
from tests.magnetic.native_harness import NATIVE, Rig
from experiments.magnetic_validation.analyze_results import errors
from experiments.magnetic_validation.generate_report import generate


def fields(t):
    # Piecewise-linear reversals are sampled exactly, including extrema.
    return {
        'constant_positive': np.full_like(t, 30),
        'constant_negative': np.full_like(t, -30),
        'zero': np.zeros_like(t),
        'increasing': t/10,
        'decreasing': -t/10,
        'sinusoid': 30*np.sin(2*np.pi*t/100),
        'minor': np.interp(t, [0, 100, 200, 300, 400, 500, 600], [0, 40, -10, 20, 5, -40, 0]),
        'saturation': np.interp(t, [0, 150, 450, 600], [0, 1e5, -1e5, 0]),
    }


def native_controlled(p, t, H, B0):
    """Controlled C++ ODE evaluation with an independent fixed-step RK4 driver.

    This isolates the constitutive equations; it does NOT claim RKF45 validation.
    Two synthetic message samples establish the exact imposed Hdot at each
    stage. UpdateState's projection is overwritten by the requested stage S.
    """
    rig = Rig('one', field=(30e-6, 0, MU0*H[0]))
    rod = rig.rods[0]
    rod.Bs, rod.Br, rod.Hc = p.Bs, p.Br, p.Hc
    rod.Reset(0)
    state = rig.state(rod)
    S = np.empty(len(t))
    S[0] = float(p.state(B0))
    torques = np.empty((len(t), 3))
    counter = 0

    def rhs(s, h, hd):
        nonlocal counter
        counter += 2
        rig.write_field([30e-6, 0, MU0*(h-hd)])
        rod.UpdateState((counter-1)*1_000_000_000)
        rig.write_field([30e-6, 0, MU0*h])
        rod.UpdateState(counter*1_000_000_000)
        state.setState([[float(s)]])
        return rig.rod_sample(rod)

    _, torques[0] = rhs(S[0], H[0], 0)
    for i in range(1, len(t)):
        # Subdivide large ramps; do not let explicit RK4 stability define the test.
        n = max(1, int(np.ceil(abs(H[i]-H[i-1])/(p.Hc*.05))))
        dt = (t[i]-t[i-1])/n
        hd = (H[i]-H[i-1])/(t[i]-t[i-1])
        s = S[i-1]
        for j in range(n):
            h = H[i-1]+j*dt*hd
            a = rhs(s, h, hd)[0]
            b = rhs(s+dt*a/2, h+dt*hd/2, hd)[0]
            c = rhs(s+dt*b/2, h+dt*hd/2, hd)[0]
            d = rhs(s+dt*c, h+dt*hd, hd)[0]
            s += dt*(a+2*b+2*c+d)/6
        S[i] = s
        _, torques[i] = rhs(s, H[i], hd)
    return p.flux(S), S, torques


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('experiments/magnetic_validation/output'))
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--orbital', action='store_true')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    checks = []

    def record(name, status, details):
        checks.append(dict(name=name, status=status, details=details))
        print(f'{status}: {name}', flush=True)

    class Results(unittest.TextTestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            record(test.id(), 'PASS', 'unittest criterion met')
        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            record(test.id(), 'NOT RUN', reason)
        def addFailure(self, test, err):
            super().addFailure(test, err)
            record(test.id(), 'FAIL', self._exc_info_to_string(err, test))
        def addError(self, test, err):
            super().addError(test, err)
            record(test.id(), 'FAIL', self._exc_info_to_string(err, test))
        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                record(subtest.id(), 'FAIL', self._exc_info_to_string(err, test))

    suite = unittest.defaultTestLoader.discover('tests/magnetic', top_level_dir='.')
    with (args.output/'tests.txt').open('w', encoding='utf-8') as stream:
        test_result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=Results).run(suite)
    record('magnetic unittest execution', 'PASS' if test_result.wasSuccessful() else 'FAIL',
           dict(run=test_result.testsRun, skipped=len(test_result.skipped),
                failures=len(test_result.failures), errors=len(test_result.errors),
                note='PASS here means executed tests passed; skips remain NOT RUN'))
    plots = []
    p = Material()
    t = np.linspace(0, 600, 2401)
    for material_name, p in [('z', Material()), ('xy', Material(Br=.003, Hc=15))]:
        for name, H in fields(t).items():
            B0 = float(p.flux(p.k*H[0]))
            B = trajectory(p, H, B0)
            # B-state RK4 supplies an independently discretized cross-check.
            rk = trajectory(p, H, B0, method='rk4', max_dH=p.Hc*.1)
            metric = errors(rk, B)
            record(f'{material_name}/{name}: B RK4 versus exact',
                   'PASS' if metric['max_absolute'] < 2e-8 else 'FAIL', metric)
            S = p.state(B)
            M = B/MU0-H
            tau = M*p.volume*30e-6
            columns = [t, H, B, S, M, tau]
            header = 'time_s,H_Am,B_T,S,M_Am,torque_y_Nm'
            if args.native and NATIVE:
                native_B, native_S, native_tau = native_controlled(p, t, H, B0)
                metric = errors(native_B, B)
                state_metric = errors(native_S, S)
                expected_tau = np.column_stack([np.zeros_like(tau), tau, np.zeros_like(tau)])
                torque_metric = errors(native_tau, expected_tau)
                passed = (metric['max_absolute'] < 2e-7
                          and state_metric['max_absolute'] <= 1e-8+1e-5*np.max(np.abs(S))
                          and torque_metric['max_absolute'] <= 1e-16+1e-5*np.max(np.abs(tau)))
                record(f'{material_name}/{name}: compiled constitutive trajectory',
                       'PASS' if passed else 'FAIL',
                       dict(B=metric, S=state_metric, M=errors(native_B/MU0-H, M), torque=torque_metric))
                columns += [native_B, native_S, native_tau[:, 1]]
                header += ',native_B_T,native_S,native_torque_y_Nm'
                if name == 'sinusoid':
                    n = round(100/(t[1]-t[0]))+1
                    expected_loss = cycle_loss(p, H[-n:], B[-n:])
                    actual_loss = cycle_loss(p, H[-n:], native_B[-n:])
                    relative_error = abs(actual_loss/expected_loss-1)
                    record(f'{material_name}/native closed-cycle loss',
                           'PASS' if actual_loss >= 0 and relative_error < 1e-4 else 'FAIL',
                           dict(actual_J=actual_loss, reference_J=expected_loss, relative_error=relative_error))
            np.savetxt(args.output/f'{material_name}_{name}.csv', np.column_stack(columns), delimiter=',', header=header, comments='')
            if name in ('sinusoid', 'minor', 'saturation'):
                plots.append((material_name, name, t, H, B, S, M, tau))
        for initial in (-p.Br, 0., p.Br):
            H = fields(t)['sinusoid']
            B = trajectory(p, H, initial)
            np.savetxt(args.output/f'{material_name}_initial_{initial:g}.csv', np.column_stack([t, H, B]), delimiter=',', header='time_s,H_Am,B_T', comments='')
            if args.native and NATIVE:
                actual, _, _ = native_controlled(p, t, H, initial)
                metric = errors(actual, B)
                record(f'{material_name}/initial B={initial}: native', 'PASS' if metric['max_absolute'] < 2e-7 else 'FAIL', metric)

    # Reference convergence, closure, torque work, and one-at-a-time sensitivity.
    convergence = []
    for dt in (1., .5, .25, .1, .025):
        time = np.arange(round(600/dt)+1)*dt
        theta = 2*np.pi*time/100
        H = 30*np.cos(theta)
        p = Material()
        B = trajectory(p, H, float(p.flux(p.k*H[0])))
        n = round(100/dt)+1
        loss = cycle_loss(p, H[-n:], B[-n:])
        tau = (B/MU0-H)*p.volume*(-MU0*30*np.sin(theta))
        work = integral(tau[-n:], theta[-n:])
        convergence.append(dict(dt_s=dt, loss_J=loss, mechanical_work_J=work,
                                closure_T=abs(float(B[-1]-B[-n])), work_balance_relative=abs(work+loss)/loss))
    for row in convergence:
        row['loss_relative_to_0025s'] = abs(row['loss_J']/convergence[-1]['loss_J']-1)
    record('reference cycle energy and sampling convergence', 'PASS' if convergence[-2]['work_balance_relative'] < 1e-4 else 'FAIL', convergence)
    sensitivity = []
    H = 30*np.sin(2*np.pi*np.linspace(0, 600, 6001)/100)
    for base_name, base in [('z', Material()), ('xy', Material(Br=.003, Hc=15))]:
        for parameter in ('Bs', 'Br', 'Hc', 'volume'):
            for factor in (.5, 1., 2.):
                p = replace(base, **{parameter: getattr(base, parameter)*factor})
                B = trajectory(p, H)
                sensitivity.append(dict(material=base_name, parameter=parameter, factor=factor,
                                        loss_J=cycle_loss(p, H[-1001:], B[-1001:])))
    record('material sensitivity (not confidence intervals)', 'INCONCLUSIVE', sensitivity)
    # Quantify reset projection without pretending this is an executed C++ run.
    p = Material()
    H0 = 30e-6/MU0
    projected_B = float(p.bounds(H0)[0])
    record('initialization source-audit calculation at axial 30 uT', 'INCONCLUSIVE',
           dict(requested_M0_Am=0, projected_M_Am=projected_B/MU0-H0,
                projection_VHdeltaB_J=p.volume*H0*projected_B,
                explanation='Reset assumes H=0; projection at nonzero H changes M0. This is an open-path energy term, not a cycle loss.'))
    if args.native and NATIVE:
        native_convergence(args.output, record)
    else:
        record('compiled controlled histories and RKF45 convergence experiments', 'NOT RUN',
               'Basilisk unavailable' if not NATIVE else 'request --native')
    if args.orbital and NATIVE:
        orbital_convergence(args.output, record)
    else:
        record('orbital WMM convergence and detumbling', 'NOT RUN', 'requires Basilisk and --orbital; long-term settling not established')
    if args.orbital and NATIVE:
        from experiments.magnetic_validation.wmm_validation import compare_wmm
        wmm = compare_wmm()
        record('independent WMM reference-vector comparison',
               'PASS' if wmm['max_absolute_nT'] <= wmm['tolerance_nT'] else 'FAIL', wmm)
    else:
        record('independent WMM reference-vector comparison', 'NOT RUN', 'requires Basilisk and --orbital')
    record('hardware magnetic moment, rod calibration and coupling', 'INCONCLUSIVE', 'No part number, B-H measurements, heat treatment, temperature or magnetic layout supplied')
    try:
        make_plots(args.output, plots, sensitivity)
        record('plots', 'PASS', 'reference_histories.png and sensitivity.png generated; reference curves only')
    except ImportError as exc:
        record('plots', 'NOT RUN', str(exc))
    sources = list(Path('ExternalModules/hysteresisRods').glob('*')) + list(Path('ExternalModules/permanentMagnet').glob('*')) + [Path('perovsat/config.py')]
    provenance = dict(executed_at_utc=datetime.now(timezone.utc).isoformat(),
                      python=sys.version, numpy=np.__version__, platform=platform.platform(),
                      command=sys.argv, native_available=NATIVE,
                      git_revision=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                      source_sha256={str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sources if path.is_file()})
    (args.output/'results.json').write_text(json.dumps(dict(provenance=provenance, checks=checks), indent=2, allow_nan=False), encoding='utf-8')
    generate(args.output)
    return int(any(c['status'] == 'FAIL' for c in checks))


def native_convergence(output, record):
    histories = []
    for dt in (1., .5, .25, .1):
        rig = Rig('all', dt=dt, omega=(.05, .07, .02))
        rows = []
        for time in np.arange(0, 600+dt/2, dt):
            if time:
                rig.run(float(time))
            sigma = np.asarray(rig.rec.sigma_BN)[-1]
            omega = np.asarray(rig.rec.omega_BN_B)[-1]
            field = body_dcm(sigma) @ [30e-6, 0, 20e-6]
            row = [time, *omega, *rig.total_torque()]
            for rod in rig.rods:
                S = float(np.asarray(rig.state(rod).getState()).ravel()[0])
                H = field @ np.asarray(rod.u_B).reshape(3)/MU0
                p = Material(rod.Bs, rod.Br, rod.Hc, rod.V)
                B = float(p.flux(S))
                row += [H, B, B/MU0-H]
            rows.append(row)
        a = np.asarray(rows)
        np.savetxt(output/f'native_rkf45_{dt:g}.csv', a, delimiter=',')
        histories.append(a)
    fine = histories[-1]
    metrics = []
    for dt, a in zip((1., .5, .25, .1), histories):
        interp = np.column_stack([np.interp(a[:, 0], fine[:, 0], fine[:, j]) for j in range(1, a.shape[1])])
        energy = sum(Material().volume*integral(a[:, j], a[:, j+1]) for j in range(7, a.shape[1], 3))
        metrics.append(dict(dt_s=dt, omega=errors(a[:, 1:4], interp[:, :3]), torque=errors(a[:, 4:7], interp[:, 3:6]),
                            rod_histories=errors(a[:, 7:], interp[:, 6:]), open_path_HdB_J=energy,
                            final_rate_rad_s=float(np.linalg.norm(a[-1, 1:4]))))
    record('RKF45 constant inertial field convergence', 'PASS' if metrics[2]['omega']['max_absolute'] < 1e-4 else 'FAIL', metrics)
    record('native damping energy interpretation', 'INCONCLUSIVE', 'Open-path H dB includes stored-energy changes; native closed-cycle balance and long-term detumbling require further analysis. CSV retains all eight rods.')


def orbital_convergence(output, record):
    from perovsat.simulation import PerovSatSimulation
    from perovsat.run_config import RunConfig
    rates = []
    for dt in (1., .5, .25, .1):
        sim = PerovSatSimulation(RunConfig(name=f'magnetic_orbit_{dt:g}', duration_s=6000, timestep_s=dt,
                                          record_period_s=1., output_dir=str(output/f'orbit_{dt:g}')))
        sim.run()
        a = np.asarray(sim.log.attitude.omega_B)
        rates.append(a)
        np.save(output/f'orbit_rates_{dt:g}.npy', a)
    metrics = [errors(a, rates[-1]) for a in rates[:-1]]
    record('one-orbit angular-rate convergence', 'PASS' if metrics[-1]['max_absolute'] < 1e-4 else 'FAIL', metrics)


def make_plots(output, plots, sensitivity):
    os.environ.setdefault('MPLCONFIGDIR', str((output/'.mplconfig').resolve()))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(6, 4, figsize=(16, 19), constrained_layout=True)
    for row, (material, name, t, H, B, S, M, tau) in zip(axes, plots):
        for ax, x, y, xlabel, ylabel in zip(row, [H, t, t, t], [B, M, S, tau*1e6],
                                         ['H (A/m)', 'Time (s)', 'Time (s)', 'Time (s)'],
                                         ['Rod B (T)', 'M (A/m)', 'S', 'Torque Y (uN m)']):
            ax.plot(x, y, lw=1)
            ax.set(xlabel=xlabel, ylabel=ylabel, title=f'{material}: {name}')
            ax.grid(alpha=.25)
        p = Material() if material == 'z' else Material(Br=.003, Hc=15)
        h_grid = np.linspace(min(H), max(H), 501)
        for bound in p.bounds(h_grid):
            row[0].plot(h_grid, bound, '--', color='gray', lw=.7)
    fig.suptitle('Independent reference histories — these curves are not compiled-module outputs', fontsize=16)
    fig.savefig(output/'reference_histories.png', dpi=130)
    plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    for ax, material in zip(axes, ['z', 'xy']):
        for parameter in ('Bs', 'Br', 'Hc', 'volume'):
            items = [v for v in sensitivity if v['material'] == material and v['parameter'] == parameter]
            ax.plot([v['factor'] for v in items], [v['loss_J']*1e6 for v in items], 'o-', label=parameter)
        ax.set(title=material+' rods, +/-30 A/m', xlabel='Parameter multiplier', ylabel='Loss per cycle (uJ)')
        ax.legend()
        ax.grid(alpha=.25)
    fig.savefig(output/'sensitivity.png', dpi=150)
    plt.close(fig)


if __name__ == '__main__':
    raise SystemExit(main())
