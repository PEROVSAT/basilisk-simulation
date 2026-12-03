"""Sun angles on the +Z and -X perovskite faces.

One long detumble at the insertion epoch classifies tumble, capture, and
locked flight, and measures the residual roll about the magnet. Locked orbits
are then restarted across a year of beta, with body +Z on the field and that
same residual roll. The figures are:

- ``payload_stages.png`` — detumble timeline and one orbit from each regime
- ``payload_orbits.png`` — locked sun angle versus argument of latitude
- ``payload_clustering.png`` — where the year's orbits sit relative to nominal

Power stays off. Incidence is geometric; eclipse is marked and is left out of
the median.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from perovsat import Config, OrbitConfig, Simulation, TimeConfig
from perovsat.config import HysteresisRodsConfig, InitialStateConfig
from perovsat.defaults import EPOCH_UTC, MAGNET_DIPOLE_AM2, ORBIT_RAAN_DEG
from perovsat.observations.sun_angles import (
    PAYLOAD_FACES,
    SPIN_REVS_PER_ORBIT,
    DetumbleStages,
    OrbitCondition,
    alignment_to_body_z_deg,
    argument_of_latitude_deg,
    build_payload_orbit,
    classify_detumble,
    design_orbit_period_s,
    extreme_orbit,
    first_revolution,
    last_revolution,
    later_year_conditions,
    mrp_aligning_body_z,
    near_nominal_fraction,
    nominal_orbit,
    roll_about_body_z,
    slice_geometry,
    time_slice,
    transverse_envelope_deg,
)
from perovsat.recording import record_attitude, record_eclipse, record_mag, record_sun
from runners.illumination.plots import (
    RegimeView,
    TumbleView,
    plot_clustering,
    plot_locked_ensemble,
    plot_payload_stages,
)

HERE_OUTPUT_NAME = "output"
STEP_S = 10.0
LONG_DAYS = 30
LOCKED_ORBITS = 4
TUMBLE_ORBITS = 2
YEAR_SAMPLES = 24


@dataclass
class Recording:
    t: np.ndarray
    r: np.ndarray
    v: np.ndarray
    sigma: np.ndarray
    omega: np.ndarray
    b_n: np.ndarray
    sun: np.ndarray
    shadow: np.ndarray


def main() -> None:
    from pathlib import Path

    out = Path(__file__).resolve().parent / HERE_OUTPUT_NAME
    print(
        f"Illumination survey: {LONG_DAYS}-day detumble, then locked orbits "
        f"across one year of beta."
    )
    period = design_orbit_period_s()
    long = _simulate(
        _config("illumination-detumble", LONG_DAYS * 86400.0),
        eclipse=True,
        every_s=30.0,
    )
    alignment = alignment_to_body_z_deg(long.sigma, long.b_n)
    stages = classify_detumble(long.t, alignment, period)
    _print_stages(stages, long, alignment, period)

    regimes = _regime_views(long, stages)
    tumble_window = _span_orbit(long, stages.tumble, "first")
    if tumble_window is None:
        tumble_window = _opening_orbit(long)
    insertion_tumble = _tumble_view(long, "insertion", tumble_window)
    if stages.locked is None:
        plot_payload_stages(
            long.t,
            np.degrees(np.linalg.norm(long.omega, axis=1)),
            alignment,
            np.degrees(long.omega[:, 2]),
            stages,
            regimes,
            [insertion_tumble],
            out,
        )
        raise SystemExit("detumble did not lock; extend LONG_DAYS and rerun")

    roll_rad, roll_rate, revs = _settled_roll(long, stages)
    spans_orbit = revs >= SPIN_REVS_PER_ORBIT
    _print_roll(roll_rate, revs, spans_orbit, period)

    conditions = (
        OrbitCondition(0.0, EPOCH_UTC, ORBIT_RAAN_DEG, True),
        *later_year_conditions(YEAR_SAMPLES),
    )
    orbits = [
        _locked_orbit(condition, roll_rad, roll_rate, spans_orbit)
        for condition in conditions
    ]
    _print_alignment(orbits)

    tumble_views = [insertion_tumble]
    for condition, label in _tumble_cases(orbits, conditions):
        recording = _simulate(
            _config(
                f"illumination-tumble-{label}",
                _orbit_duration(TUMBLE_ORBITS),
                epoch=condition.epoch_utc,
                raan=condition.raan_deg,
            ),
            eclipse=True,
        )
        tumble_views.append(_tumble_view(recording, label, _opening_orbit(recording)))

    plot_payload_stages(
        long.t,
        np.degrees(np.linalg.norm(long.omega, axis=1)),
        alignment,
        np.degrees(long.omega[:, 2]),
        stages,
        regimes,
        tumble_views,
        out,
        spans_orbit=spans_orbit,
    )
    plot_locked_ensemble(orbits, spans_orbit, out)
    plot_clustering(orbits, out)
    _print_scores(orbits)


def _config(
    name: str,
    duration_s: float,
    *,
    epoch: str | None = None,
    raan: float | None = None,
    sigma: tuple[float, float, float] | None = None,
    omega: tuple[float, float, float] | None = None,
    eclipse: bool = True,
    magnetics: bool = True,
) -> Config:
    initial_fields = {}
    if epoch is not None:
        initial_fields["epoch_utc"] = epoch
    if sigma is not None:
        initial_fields["sigma_bn"] = sigma
    if omega is not None:
        initial_fields["omega_b_rad_s"] = omega
    return Config(
        name=name,
        power=None,
        eclipse=eclipse,
        permanent_magnet=MAGNET_DIPOLE_AM2 if magnetics else None,
        hysteresis_rods=HysteresisRodsConfig() if magnetics else None,
        wmm=not magnetics,
        orbit=OrbitConfig() if raan is None else OrbitConfig(raan_deg=raan),
        initial=InitialStateConfig(**initial_fields) if initial_fields else InitialStateConfig(),
        time=TimeConfig(step_s=STEP_S, duration_s=duration_s),
    )


def _simulate(cfg: Config, *, eclipse: bool, every_s: float = STEP_S) -> Recording:
    sim = Simulation(cfg)
    attitude = record_attitude(sim, every_s=every_s)
    magnetic = record_mag(sim, every_s=every_s)
    sun = record_sun(sim, every_s=every_s)
    shadow_handle = record_eclipse(sim, every_s=every_s) if eclipse else None
    result = sim.run()
    if result.status != "complete":
        raise SystemExit(f"{cfg.name} {result.status}")
    print(
        f"  {cfg.name}: {result.sim_time_s / 3600.0:.1f} h simulated "
        f"in {result.wall_elapsed_s:.1f} s"
    )
    att = attitude.read()
    mag = magnetic.read()
    sun_data = sun.read()
    times = [att.t, mag.t, sun_data.t]
    shadow = np.ones(att.t.shape, dtype=np.float64)
    if shadow_handle is not None:
        eclipse_data = shadow_handle.read()
        times.append(eclipse_data.t)
        shadow = eclipse_data.shadow_factor
    _require_same_time(*times)
    return Recording(
        att.t,
        att.r_BN_N,
        att.v_BN_N,
        att.sigma_BN,
        att.omega_B,
        mag.B_N,
        sun_data.r_SN_N,
        shadow,
    )


def _locked_orbit(condition: OrbitCondition, roll_rad: float, roll_rate: float, spans_orbit: bool):
    probe = _simulate(
        _config(
            f"illumination-probe-{condition.day:.0f}",
            STEP_S,
            epoch=condition.epoch_utc,
            raan=condition.raan_deg,
            eclipse=False,
            magnetics=False,
        ),
        eclipse=False,
    )
    sigma, omega = _locked_state(probe, roll_rad, roll_rate)
    recording = _simulate(
        _config(
            f"illumination-locked-{condition.day:.0f}",
            _orbit_duration(LOCKED_ORBITS),
            epoch=condition.epoch_utc,
            raan=condition.raan_deg,
            sigma=sigma,
            omega=omega,
        ),
        eclipse=True,
    )
    window = _closing_orbit(recording)
    geom = slice_geometry(
        recording.r[window],
        recording.v[window],
        recording.sigma[window],
        recording.sun[window],
        recording.shadow[window],
        recording.b_n[window],
    )
    orbit = build_payload_orbit(
        geom,
        day=condition.day,
        insertion=condition.insertion,
        spans_orbit=spans_orbit,
    )
    tag = "insertion" if condition.insertion else f"day {condition.day:5.1f}"
    print(
        f"  {tag}: β {orbit.beta_deg:+6.1f}°  align {orbit.alignment_deg:5.1f}°  "
        f"+Z {orbit.median_facing_deg['+Z']:5.1f}°  "
        f"-X {orbit.median_facing_deg['-X']:5.1f}°"
    )
    return orbit


def _locked_state(
    probe: Recording,
    roll_rad: float,
    roll_rate: float,
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    index = _field_index(probe.b_n)
    field = probe.b_n[index]
    reference = np.cross(probe.r[index], probe.v[index])
    sigma = mrp_aligning_body_z(field, reference, roll_rad)
    rate = 0.0 if abs(roll_rate) < 1e-6 else float(roll_rate)
    return tuple(float(value) for value in sigma), (0.0, 0.0, rate)


def _settled_roll(recording: Recording, stages: DetumbleStages) -> tuple[float, float, float]:
    assert stages.locked is not None
    window = _span_orbit(recording, stages.locked, "last")
    assert window is not None
    index = window.stop - 1
    reference = np.cross(recording.r[index], recording.v[index])
    roll = roll_about_body_z(
        recording.sigma[index : index + 1],
        recording.b_n[index : index + 1],
        reference.reshape(1, 3),
    )
    rate = float(np.median(recording.omega[window, 2]))
    revs = abs(rate) * design_orbit_period_s() / (2.0 * math.pi)
    return float(roll[0]), rate, revs


def _regime_views(recording: Recording, stages: DetumbleStages) -> list[RegimeView]:
    views = []
    assignments = (
        ("tumble", stages.tumble, "first"),
        ("capture", stages.capture, "center"),
        ("locked", stages.locked, "last"),
    )
    for name, span, mode in assignments:
        if span is None:
            continue
        window = _span_orbit(recording, span, mode)
        if window is None:
            continue
        geom = slice_geometry(
            recording.r[window],
            recording.v[window],
            recording.sigma[window],
            recording.sun[window],
            recording.shadow[window],
            recording.b_n[window],
        )
        best, worst = transverse_envelope_deg(geom.sun_body)
        views.append(
            RegimeView(
                name,
                geom.beta_deg,
                geom.latitude_deg,
                geom.shadow,
                geom.incidence_deg,
                best,
                worst,
            )
        )
    return views


def _tumble_view(recording: Recording, label: str, window: slice) -> TumbleView:
    geom = slice_geometry(
        recording.r[window],
        recording.v[window],
        recording.sigma[window],
        recording.sun[window],
        recording.shadow[window],
        recording.b_n[window],
    )
    sunlit = geom.shadow >= 0.5
    return TumbleView(
        f"{label} (β {geom.beta_deg:+.0f}°)",
        {face: geom.incidence_deg[face][sunlit] for face in PAYLOAD_FACES},
    )


def _tumble_cases(orbits, conditions: tuple[OrbitCondition, ...]):
    insertion = next(orbit for orbit in orbits if orbit.insertion)
    zero = min(orbits, key=lambda orbit: abs(orbit.beta_deg))
    extreme = max(orbits, key=lambda orbit: abs(orbit.beta_deg))
    chosen = []
    seen = set()
    for orbit, label in ((zero, "near 0°"), (extreme, "largest |β|")):
        if abs(orbit.beta_deg - insertion.beta_deg) < 2.0 or orbit.day in seen:
            continue
        seen.add(orbit.day)
        condition = next(item for item in conditions if item.day == orbit.day)
        chosen.append((condition, label))
    return chosen


def _opening_orbit(recording: Recording) -> slice:
    latitude = argument_of_latitude_deg(recording.r, recording.v)
    return first_revolution(latitude)


def _closing_orbit(recording: Recording) -> slice:
    latitude = argument_of_latitude_deg(recording.r, recording.v)
    return last_revolution(latitude)


def _span_orbit(recording: Recording, span, mode: str) -> slice | None:
    window = time_slice(recording.t, span.start_s, span.end_s)
    if window.stop - window.start < 2:
        return None
    if mode == "center":
        duration = float(recording.t[window.stop - 1] - recording.t[window.start])
        period = design_orbit_period_s()
        if duration > period * 1.05:
            mid = 0.5 * (span.start_s + span.end_s)
            window = time_slice(recording.t, mid - 0.5 * period, mid + 0.5 * period)
    latitude = argument_of_latitude_deg(recording.r[window], recording.v[window])
    inner = first_revolution(latitude) if mode != "last" else last_revolution(latitude)
    return slice(window.start + inner.start, window.start + inner.stop)


def _field_index(field: np.ndarray) -> int:
    magnitude = np.linalg.norm(field, axis=1)
    usable = np.flatnonzero(np.isfinite(magnitude) & (magnitude > 1e-8))
    if usable.size == 0:
        raise RuntimeError("WMM returned no magnetic field")
    return int(usable[0])


def _orbit_duration(orbits: int) -> float:
    steps = math.ceil(orbits * design_orbit_period_s() / STEP_S - 1e-9)
    return steps * STEP_S


def _require_same_time(*times: np.ndarray) -> None:
    first = times[0]
    for other in times[1:]:
        if other.shape != first.shape or not np.array_equal(other, first):
            raise RuntimeError("recorders returned different timestamps")


def _print_stages(stages: DetumbleStages, recording: Recording, alignment: np.ndarray, period: float) -> None:
    def _span(label: str, span) -> None:
        if span is None or span.end_s <= span.start_s:
            print(f"  {label:<8} not reached")
            return
        print(f"  {label:<8} {_hours(span.start_s)} → {_hours(span.end_s)}")

    print("Detumble stages")
    _span("tumble", stages.tumble)
    _span("capture", stages.capture)
    _span("locked", stages.locked)
    tail = last_revolution(argument_of_latitude_deg(recording.r, recording.v))
    print(
        f"  last orbit median +Z/B angle {float(np.median(alignment[tail])):.1f}° "
        f"(period {period / 60.0:.1f} min)"
    )


def _print_roll(rate: float, revs: float, spans_orbit: bool, period: float) -> None:
    mode = "spinning; -X is reported as a clock-angle distribution" if spans_orbit else (
        "settled; -X keeps this clock angle, with the other angles drawn as an envelope"
    )
    print(
        f"Residual roll about +Z: {math.degrees(rate):+.3f} deg/s "
        f"({revs:.2f} rev/orbit, orbit {period / 60.0:.1f} min) — {mode}"
    )


def _print_alignment(orbits) -> None:
    angles = np.array([orbit.alignment_deg for orbit in orbits], dtype=np.float64)
    print(
        f"Locked restarts stayed on the field: "
        f"median {float(np.median(angles)):.1f}°, worst {float(np.max(angles)):.1f}°"
    )


def _print_scores(orbits) -> None:
    nominal = nominal_orbit(orbits)
    print("\nPayload sun angles after capture")
    print("Median is the sunlit, facing incidence. Fractions are shares of the orbit.")
    print(f"Nominal orbit is the median beta, β = {nominal.beta_deg:+.1f}°.")
    for face in PAYLOAD_FACES:
        minimum = extreme_orbit(orbits, face, lowest=True)
        maximum = extreme_orbit(orbits, face, lowest=False)
        share = near_nominal_fraction(orbits, face, nominal)
        print(f"\n{face}")
        print(f"  {'role':<16} {'beta':>8} {'median':>8} {'<45°':>8} {'<60°':>8}")
        for role, orbit in (("minimum", minimum), ("nominal", nominal), ("maximum", maximum)):
            median = orbit.median_facing_deg[face]
            below_45, below_60 = orbit.fraction_below[face]
            median_text = "n/a" if not math.isfinite(median) else f"{median:.1f}°"
            print(
                f"  {role:<16} {orbit.beta_deg:+7.1f}° {median_text:>8} "
                f"{below_45 * 100:7.1f}% {below_60 * 100:7.1f}%"
            )
        print(f"  orbits within 10° of the nominal median: {share * 100:.0f}%")


def _hours(seconds: float) -> str:
    if abs(seconds) >= 48 * 3600.0:
        return f"{seconds / 86400.0:.2f} d"
    return f"{seconds / 3600.0:.2f} h"


if __name__ == "__main__":
    main()
