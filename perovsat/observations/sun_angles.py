"""Payload sun angles for the +Z and -X perovskite faces.

Pure NumPy. The permanent magnet lies on body +Z, so after capture that face
nods with the angle between the local field and the Sun. -X is perpendicular
to the dipole. The magnet does not restore rotation about Z, so -X also
depends on the roll about the field.

Incidence is the angle between the outward normal and the Sun: 0° is face-on,
90° is edge-on, and above 90° the face looks away. Eclipse is not folded into
the angle. An orbit is ranked by the median incidence over samples that are
in sunlight and facing the Sun. Nominal is the median beta of the ensemble,
not the June 21 insertion state.

Beta samples over a year use a J2 nodal rate only to choose epochs and RAAN.
The propagator itself stays Keplerian; each sample is a separate orbit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np

from perovsat import defaults
from perovsat.observations.faces import FACE_NORMALS, body_sun_direction, mrp_to_dcm

PAYLOAD_FACES: tuple[str, ...] = ("+Z", "-X")

# Ranking and stage boundaries. Stages use a one-orbit rolling window of the
# angle between body +Z and the local field.
FACING_LIMIT_DEG = 90.0
FRACTION_THRESHOLDS_DEG = (45.0, 60.0)
NEAR_NOMINAL_DEG = 10.0
TUMBLE_MEDIAN_DEG = 45.0
LOCK_MEDIAN_DEG = 15.0
LOCK_P90_DEG = 25.0
# A residual spin that covers most of a turn in one orbit fills the -X clock
# angle, so that face is reported as a spin distribution rather than one phase.
SPIN_REVS_PER_ORBIT = 0.75
LATITUDE_BIN_DEG = 5.0

_J2 = 1.08262668e-3
_MU_M3_S2 = 3.986004418e14
_MONTHS = (
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
)
_SPIN_PHASES = np.linspace(0.0, 2.0 * math.pi, 72, endpoint=False)
_FACING_PHASES = np.linspace(-0.5 * math.pi, 0.5 * math.pi, 180, endpoint=False)
_FACING_PHASES = _FACING_PHASES + (0.5 * math.pi / 180.0)


@dataclass(frozen=True)
class OrbitCondition:
    """One sampled orbit in the year's beta cycle."""

    day: float
    epoch_utc: str
    raan_deg: float
    insertion: bool = False


@dataclass(frozen=True)
class StageSpan:
    """Inclusive start and exclusive end, in seconds from the run epoch."""

    name: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class DetumbleStages:
    """Tumble, capture, and locked intervals of one detumble run.

    ``locked`` is ``None`` when +Z never stays on the field. ``capture`` is
    ``None`` when the run does not pass through a distinct transition.
    """

    period_s: float
    tumble: StageSpan
    capture: StageSpan | None
    locked: StageSpan | None


@dataclass(frozen=True)
class OrbitSlice:
    """Geometry of one revolution, already cut from a recording."""

    beta_deg: float
    alignment_deg: float
    latitude_deg: np.ndarray
    shadow: np.ndarray
    sun_body: np.ndarray
    incidence_deg: dict[str, np.ndarray]


@dataclass(frozen=True)
class PayloadOrbit:
    """One beta sample, reduced to binned sun angles and orbit scores.

    ``curves`` are the representative incidence versus argument of latitude.
    For a spinning -X that is the average over clock angle; otherwise it is
    the recorded face. ``best_deg`` and ``worst_deg`` are the -X clock-angle
    extremes and are ``None`` on the +Z-only view stored per face inside
    ``curves``.
    """

    beta_deg: float
    day: float
    insertion: bool
    alignment_deg: float
    latitude_deg: np.ndarray
    eclipse: np.ndarray
    curves: dict[str, np.ndarray]
    best_deg: np.ndarray | None
    worst_deg: np.ndarray | None
    median_facing_deg: dict[str, float]
    fraction_below: dict[str, tuple[float, float]]
    sunlit_incidence_deg: dict[str, np.ndarray]


def design_orbit_period_s() -> float:
    """Keplerian period of the design orbit, in seconds."""

    a_m = (defaults.ORBIT_R_EARTH_KM + defaults.ORBIT_ALTITUDE_KM) * 1000.0
    return 2.0 * math.pi * math.sqrt(a_m**3 / _MU_M3_S2)


def raan_rate_deg_s() -> float:
    """J2 nodal rate of the design orbit, degrees per second.

    Used only to place year samples. Negative for this prograde inclination.
    """

    a_m = (defaults.ORBIT_R_EARTH_KM + defaults.ORBIT_ALTITUDE_KM) * 1000.0
    re_m = defaults.ORBIT_R_EARTH_KM * 1000.0
    mean_motion = math.sqrt(_MU_M3_S2 / a_m**3)
    inc = math.radians(defaults.ORBIT_INCLINATION_DEG)
    eccentricity = defaults.ORBIT_ECCENTRICITY
    rad_s = (
        -1.5
        * mean_motion
        * _J2
        * (re_m / a_m) ** 2
        * math.cos(inc)
        / (1.0 - eccentricity**2) ** 2
    )
    return math.degrees(rad_s)


def parse_epoch(text: str) -> datetime:
    """Parse a Basilisk UTC epoch string into an aware datetime."""

    year, month, day, clock, zone = text.split()
    if zone != "(UTC)":
        raise ValueError(f"epoch must be marked (UTC), got {text!r}")
    hour, minute, second = clock.split(":")
    seconds = float(second)
    whole = int(seconds)
    micro = int(round((seconds - whole) * 1_000_000))
    return datetime(
        int(year),
        _MONTHS.index(month) + 1,
        int(day),
        int(hour),
        int(minute),
        whole,
        micro,
        tzinfo=timezone.utc,
    )


def format_epoch(when: datetime) -> str:
    """Format ``when`` as a Basilisk UTC epoch string."""

    tenths = when.microsecond // 100_000
    month = _MONTHS[when.month - 1]
    return (
        f"{when.year:04d} {month} {when.day:02d} "
        f"{when.hour:02d}:{when.minute:02d}:{when.second:02d}.{tenths} (UTC)"
    )


def later_year_conditions(count: int = 24) -> tuple[OrbitCondition, ...]:
    """Orbits spread over the year after insertion, excluding day 0.

    RAAN advances at :func:`raan_rate_deg_s` so the samples follow the
    precession cycle rather than one frozen node.
    """

    if count < 1:
        raise ValueError(f"count must be >= 1, got {count}")
    start = parse_epoch(defaults.EPOCH_UTC)
    rate = raan_rate_deg_s()
    raan0 = defaults.ORBIT_RAAN_DEG
    days = np.linspace(365.0 / count, 365.0, count)
    conditions = []
    for day in days:
        day_f = float(day)
        when = start + timedelta(days=day_f)
        raan = math.fmod(raan0 + rate * day_f * 86400.0, 360.0)
        if raan < 0.0:
            raan += 360.0
        conditions.append(OrbitCondition(day_f, format_epoch(when), raan, False))
    return tuple(conditions)


def dcm_to_mrp(dcm: np.ndarray) -> np.ndarray:
    """MRP ``sigma_BN`` for a direction-cosine matrix.

    The scalar quaternion is kept positive, so the result is the short
    rotation (``|sigma| <= 1``). This is the inverse of
    :func:`perovsat.observations.faces.mrp_to_dcm`.
    """

    c = np.asarray(dcm, dtype=np.float64)
    trace = float(c[0, 0] + c[1, 1] + c[2, 2])
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        qw = 0.25 * scale
        qx = (c[1, 2] - c[2, 1]) / scale
        qy = (c[2, 0] - c[0, 2]) / scale
        qz = (c[0, 1] - c[1, 0]) / scale
    elif c[0, 0] > c[1, 1] and c[0, 0] > c[2, 2]:
        scale = math.sqrt(1.0 + c[0, 0] - c[1, 1] - c[2, 2]) * 2.0
        qw = (c[1, 2] - c[2, 1]) / scale
        qx = 0.25 * scale
        qy = (c[0, 1] + c[1, 0]) / scale
        qz = (c[0, 2] + c[2, 0]) / scale
    elif c[1, 1] > c[2, 2]:
        scale = math.sqrt(1.0 + c[1, 1] - c[0, 0] - c[2, 2]) * 2.0
        qw = (c[2, 0] - c[0, 2]) / scale
        qx = (c[0, 1] + c[1, 0]) / scale
        qy = 0.25 * scale
        qz = (c[1, 2] + c[2, 1]) / scale
    else:
        scale = math.sqrt(1.0 + c[2, 2] - c[0, 0] - c[1, 1]) * 2.0
        qw = (c[0, 1] - c[1, 0]) / scale
        qx = (c[0, 2] + c[2, 0]) / scale
        qy = (c[1, 2] + c[2, 1]) / scale
        qz = 0.25 * scale
    if qw < 0.0:
        qw, qx, qy, qz = -qw, -qx, -qy, -qz
    return np.array([qx, qy, qz], dtype=np.float64) / (1.0 + qw)


def mrp_aligning_body_z(
    axis_n: np.ndarray,
    reference_n: np.ndarray,
    roll_rad: float,
) -> np.ndarray:
    """MRP that puts body +Z on ``axis_n`` with a roll about that axis.

    Zero roll puts body +X on ``normalize(reference_n × axis_n)``. ``roll_rad``
    rotates +X toward +Y about +Z. ``axis_n`` is the inertial direction of the
    magnetic field at the instant being matched.
    """

    z_hat = _unit(np.asarray(axis_n, dtype=np.float64))
    reference = np.asarray(reference_n, dtype=np.float64)
    x_hat, y_hat = _transverse_basis(z_hat, reference)
    cosine = math.cos(roll_rad)
    sine = math.sin(roll_rad)
    x_rolled = cosine * x_hat + sine * y_hat
    y_rolled = -sine * x_hat + cosine * y_hat
    dcm = np.stack((x_rolled, y_rolled, z_hat), axis=0)
    return dcm_to_mrp(dcm)


def roll_about_body_z(
    sigma_bn: np.ndarray,
    axis_n: np.ndarray,
    reference_n: np.ndarray,
) -> np.ndarray:
    """Roll of body +X about ``axis_n``, using the same zero as :func:`mrp_aligning_body_z`.

    ``sigma_bn``, ``axis_n``, and ``reference_n`` are ``(N, 3)``. Returns
    radians, shape ``(N,)``, in ``(-pi, pi]``.
    """

    sigma = np.asarray(sigma_bn, dtype=np.float64)
    z_hat = _unit_rows(np.asarray(axis_n, dtype=np.float64))
    reference = np.asarray(reference_n, dtype=np.float64)
    x_hat, y_hat = _transverse_basis_rows(z_hat, reference)
    body_x = mrp_to_dcm(sigma)[:, 0, :]
    body_x = body_x - z_hat * np.sum(body_x * z_hat, axis=1)[:, None]
    body_norm = np.linalg.norm(body_x, axis=1)
    if np.any(body_norm < 1e-8):
        raise ValueError("body +X lies on the reference axis; roll is undefined")
    body_x = body_x / body_norm[:, None]
    cosine = np.sum(body_x * x_hat, axis=1)
    sine = np.sum(body_x * y_hat, axis=1)
    return np.arctan2(sine, cosine)


def face_incidence_deg(sun_body: np.ndarray, face: str) -> np.ndarray:
    """Incidence of ``face`` in degrees, from a body-frame Sun unit vector."""

    normal = np.array(FACE_NORMALS[face], dtype=np.float64)
    cosine = np.clip(np.asarray(sun_body, dtype=np.float64) @ normal, -1.0, 1.0)
    return np.degrees(np.arccos(cosine))


def alignment_to_body_z_deg(sigma_bn: np.ndarray, b_n: np.ndarray) -> np.ndarray:
    """Angle in degrees between body +Z and the inertial field ``b_n``."""

    sigma = np.asarray(sigma_bn, dtype=np.float64)
    field = _unit_rows(np.asarray(b_n, dtype=np.float64))
    body = np.einsum("nij,nj->ni", mrp_to_dcm(sigma), field)
    return np.degrees(np.arccos(np.clip(body[:, 2], -1.0, 1.0)))


def argument_of_latitude_deg(r_n: np.ndarray, v_n: np.ndarray) -> np.ndarray:
    """Argument of latitude in degrees, ``[0, 360)``, from inertial r and v."""

    position = np.asarray(r_n, dtype=np.float64)
    velocity = np.asarray(v_n, dtype=np.float64)
    angular = np.cross(position, velocity)
    node = np.cross(np.array([0.0, 0.0, 1.0]), angular)
    node_norm = np.linalg.norm(node, axis=1)
    radius = np.linalg.norm(position, axis=1)
    if np.any(node_norm < 1e-6) or np.any(radius <= 0.0):
        raise ValueError("argument of latitude is undefined for this state")
    cosine = np.clip(np.sum(node * position, axis=1) / (node_norm * radius), -1.0, 1.0)
    angle = np.arccos(cosine)
    angle = np.where(position[:, 2] < 0.0, 2.0 * math.pi - angle, angle)
    return np.degrees(angle)


def beta_deg(r_n: np.ndarray, v_n: np.ndarray, r_sun_n: np.ndarray) -> np.ndarray:
    """Sun elevation out of the orbit plane, in degrees.

    Positive when the Sun lies on the same side of the plane as the orbital
    angular momentum.
    """

    position = np.asarray(r_n, dtype=np.float64)
    angular = np.cross(position, np.asarray(v_n, dtype=np.float64))
    h_hat = _unit_rows(angular)
    sun = np.asarray(r_sun_n, dtype=np.float64) - position
    s_hat = _unit_rows(sun)
    sine = np.clip(np.sum(h_hat * s_hat, axis=1), -1.0, 1.0)
    return np.degrees(np.arcsin(sine))


def transverse_envelope_deg(sun_body: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Best and worst -X incidence as the vehicle rolls about body +Z.

    Both are in degrees. Best is face-on-ward (``arccos(|s_xy|)``) and worst
    looks the other way (``arccos(-|s_xy|)``).
    """

    transverse = np.clip(_transverse_sun(sun_body), 0.0, 1.0)
    best = np.degrees(np.arccos(transverse))
    worst = np.degrees(np.arccos(-transverse))
    return best, worst


def spin_average_incidence_deg(sun_body: np.ndarray) -> np.ndarray:
    """Mean -X incidence over a uniform roll about body +Z, in degrees."""

    transverse = _transverse_sun(sun_body)
    dots = np.clip(transverse[:, None] * np.cos(_SPIN_PHASES)[None, :], -1.0, 1.0)
    return np.degrees(np.mean(np.arccos(dots), axis=1))


def sample_median_facing_deg(incidence_deg: np.ndarray, shadow: np.ndarray) -> float:
    """Median incidence of sunlit samples that face the Sun."""

    facing = _facing_mask(incidence_deg, shadow)
    if not np.any(facing):
        return float("nan")
    return float(np.median(np.asarray(incidence_deg, dtype=np.float64)[facing]))


def sample_fraction_below(
    incidence_deg: np.ndarray,
    shadow: np.ndarray,
    threshold_deg: float,
) -> float:
    """Fraction of samples that are sunlit and below ``threshold_deg``."""

    incidence = np.asarray(incidence_deg, dtype=np.float64)
    sunlit = np.asarray(shadow, dtype=np.float64) >= 0.5
    return float(np.mean(sunlit & (incidence < threshold_deg)))


def median_facing_over_spin_deg(sun_body: np.ndarray, shadow: np.ndarray) -> float:
    """Median -X incidence for uniform roll, over sunlit times and facing clocks."""

    transverse = _transverse_sun(sun_body)
    sunlit = np.asarray(shadow, dtype=np.float64) >= 0.5
    if not np.any(sunlit):
        return float("nan")
    dots = np.clip(transverse[sunlit][:, None] * np.cos(_FACING_PHASES)[None, :], -1.0, 1.0)
    angles = np.degrees(np.arccos(dots))
    facing = angles < FACING_LIMIT_DEG
    if not np.any(facing):
        return float("nan")
    return float(np.median(angles[facing]))


def spin_fraction_below(
    sun_body: np.ndarray,
    shadow: np.ndarray,
    threshold_deg: float,
) -> float:
    """Fraction of the orbit below ``threshold_deg`` if -X spins uniformly.

    Eclipse samples contribute nothing. A sunlit sample contributes the share
    of clock angles whose incidence is below the threshold.
    """

    if not 0.0 < threshold_deg < 90.0:
        raise ValueError(f"threshold must be in (0, 90), got {threshold_deg}")
    transverse = _transverse_sun(sun_body)
    sunlit = np.asarray(shadow, dtype=np.float64) >= 0.5
    cosine = math.cos(math.radians(threshold_deg))
    fraction = np.zeros(transverse.shape, dtype=np.float64)
    able = sunlit & (transverse > cosine)
    fraction[able] = np.arccos(np.clip(cosine / transverse[able], -1.0, 1.0)) / math.pi
    return float(np.mean(fraction))


def sunlit_spin_incidence_deg(sun_body: np.ndarray, shadow: np.ndarray) -> np.ndarray:
    """-X incidence samples pooling a full turn of roll at every sunlit time."""

    transverse = _transverse_sun(sun_body)
    sunlit = np.asarray(shadow, dtype=np.float64) >= 0.5
    if not np.any(sunlit):
        return np.zeros(0, dtype=np.float64)
    dots = np.clip(transverse[sunlit][:, None] * np.cos(_SPIN_PHASES)[None, :], -1.0, 1.0)
    return np.degrees(np.arccos(dots)).ravel()


def slice_geometry(
    r_n: np.ndarray,
    v_n: np.ndarray,
    sigma_bn: np.ndarray,
    r_sun_n: np.ndarray,
    shadow: np.ndarray,
    b_n: np.ndarray,
) -> OrbitSlice:
    """Incidence, beta, and alignment for one already-selected revolution."""

    sun_body = body_sun_direction(r_n, sigma_bn, r_sun_n)
    incidence = {face: face_incidence_deg(sun_body, face) for face in PAYLOAD_FACES}
    alignment = alignment_to_body_z_deg(sigma_bn, b_n)
    return OrbitSlice(
        beta_deg=float(np.median(beta_deg(r_n, v_n, r_sun_n))),
        alignment_deg=float(np.median(alignment)),
        latitude_deg=argument_of_latitude_deg(r_n, v_n),
        shadow=np.asarray(shadow, dtype=np.float64),
        sun_body=sun_body,
        incidence_deg=incidence,
    )


def latitude_grid() -> tuple[np.ndarray, np.ndarray]:
    """Bin edges and centers for argument of latitude, in degrees."""

    edges = np.linspace(0.0, 360.0, int(round(360.0 / LATITUDE_BIN_DEG)) + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    return edges, centers


def build_payload_orbit(
    geom: OrbitSlice,
    *,
    day: float,
    insertion: bool,
    spans_orbit: bool,
) -> PayloadOrbit:
    """Reduce one revolution to the curves and scores the survey plots."""

    edges, centers = latitude_grid()
    curves: dict[str, np.ndarray] = {}
    medians: dict[str, float] = {}
    fractions: dict[str, tuple[float, float]] = {}
    sunlit: dict[str, np.ndarray] = {}
    best = None
    worst = None
    for face in PAYLOAD_FACES:
        incidence = geom.incidence_deg[face]
        if face == "-X":
            best_series, worst_series = transverse_envelope_deg(geom.sun_body)
            best = _bin_median(geom.latitude_deg, best_series, edges)
            worst = _bin_median(geom.latitude_deg, worst_series, edges)
            if spans_orbit:
                series = spin_average_incidence_deg(geom.sun_body)
                medians[face] = median_facing_over_spin_deg(geom.sun_body, geom.shadow)
                fractions[face] = tuple(
                    spin_fraction_below(geom.sun_body, geom.shadow, threshold)
                    for threshold in FRACTION_THRESHOLDS_DEG
                )
                sunlit[face] = sunlit_spin_incidence_deg(geom.sun_body, geom.shadow)
            else:
                series = incidence
                medians[face] = sample_median_facing_deg(incidence, geom.shadow)
                fractions[face] = tuple(
                    sample_fraction_below(incidence, geom.shadow, threshold)
                    for threshold in FRACTION_THRESHOLDS_DEG
                )
                sunlit[face] = incidence[geom.shadow >= 0.5]
        else:
            series = incidence
            medians[face] = sample_median_facing_deg(incidence, geom.shadow)
            fractions[face] = tuple(
                sample_fraction_below(incidence, geom.shadow, threshold)
                for threshold in FRACTION_THRESHOLDS_DEG
            )
            sunlit[face] = incidence[geom.shadow >= 0.5]
        curves[face] = _bin_median(geom.latitude_deg, series, edges)
    return PayloadOrbit(
        beta_deg=geom.beta_deg,
        day=day,
        insertion=insertion,
        alignment_deg=geom.alignment_deg,
        latitude_deg=centers,
        eclipse=_eclipse_bins(geom.latitude_deg, geom.shadow, edges),
        curves=curves,
        best_deg=best,
        worst_deg=worst,
        median_facing_deg=medians,
        fraction_below=fractions,
        sunlit_incidence_deg=sunlit,
    )


def classify_detumble(
    t_s: np.ndarray,
    alignment_deg: np.ndarray,
    period_s: float,
) -> DetumbleStages:
    """Split a detumble at the rolling alignment of body +Z to the field.

    Tumble lasts until the one-orbit median alignment stays below 45°. Locked
    begins once that median stays below 15° and the 90th percentile stays
    below 25°, each for one additional orbit. Long records are classified on
    30 s samples; the boundaries are still reported on the original clock.
    """

    t = np.asarray(t_s, dtype=np.float64)
    alignment = np.asarray(alignment_deg, dtype=np.float64)
    if t.ndim != 1 or alignment.shape != t.shape or t.size < 2:
        raise ValueError("t_s and alignment_deg must be 1-D and the same length")
    if not (period_s > 0.0):
        raise ValueError(f"period_s must be positive, got {period_s}")

    # Stage spans that run to the end of the record include the last sample.
    run_end = float(t[-1] + np.median(np.diff(t)))
    if t.size > 20_000:
        dt = float(np.median(np.diff(t)))
        stride = max(1, int(round(30.0 / dt)))
        t = t[::stride]
        alignment = alignment[::stride]

    median, p90 = _rolling_orbit(t, alignment, period_s)
    valid = np.isfinite(median)
    tumble_index = _first_sustained(valid & (median < TUMBLE_MEDIAN_DEG), t, period_s)
    lock_index = _first_sustained(
        valid & (median < LOCK_MEDIAN_DEG) & (p90 < LOCK_P90_DEG),
        t,
        period_s,
    )

    start = float(t[0])
    tumble_end = run_end if tumble_index is None else float(t[tumble_index])
    lock_start = None if lock_index is None else float(t[lock_index])
    if lock_start is not None and tumble_end > lock_start:
        tumble_end = lock_start

    capture = None
    if lock_start is not None and lock_start - tumble_end > 0.0:
        capture = StageSpan("capture", tumble_end, lock_start)
    locked = None if lock_start is None else StageSpan("locked", lock_start, run_end)
    return DetumbleStages(
        period_s=float(period_s),
        tumble=StageSpan("tumble", start, tumble_end),
        capture=capture,
        locked=locked,
    )


def time_slice(t_s: np.ndarray, start_s: float, end_s: float) -> slice:
    """Slice of ``t_s`` covering ``[start_s, end_s)``."""

    t = np.asarray(t_s, dtype=np.float64)
    begin = int(np.searchsorted(t, start_s, side="left"))
    end = int(np.searchsorted(t, end_s, side="left"))
    return slice(begin, max(end, begin))


def first_revolution(latitude_deg: np.ndarray) -> slice:
    """Slice covering the first full turn of argument of latitude."""

    unwrapped = np.unwrap(np.radians(np.asarray(latitude_deg, dtype=np.float64)))
    if unwrapped.size == 0 or unwrapped[-1] - unwrapped[0] < 2.0 * math.pi:
        return slice(0, unwrapped.size)
    stop = unwrapped[0] + 2.0 * math.pi
    index = int(np.searchsorted(unwrapped, stop, side="left"))
    return slice(0, max(index, 1))


def last_revolution(latitude_deg: np.ndarray) -> slice:
    """Slice covering the last full turn of argument of latitude."""

    unwrapped = np.unwrap(np.radians(np.asarray(latitude_deg, dtype=np.float64)))
    if unwrapped.size == 0 or unwrapped[-1] - unwrapped[0] < 2.0 * math.pi:
        return slice(0, unwrapped.size)
    start = unwrapped[-1] - 2.0 * math.pi
    index = int(np.searchsorted(unwrapped, start, side="left"))
    return slice(index, unwrapped.size)


def nominal_orbit(orbits: tuple[PayloadOrbit, ...] | list[PayloadOrbit]) -> PayloadOrbit:
    """The sample whose beta is closest to the median beta."""

    if not orbits:
        raise ValueError("orbits must not be empty")
    betas = np.array([orbit.beta_deg for orbit in orbits], dtype=np.float64)
    median = float(np.median(betas))
    index = int(np.argmin(np.abs(betas - median)))
    return orbits[index]


def extreme_orbit(
    orbits: tuple[PayloadOrbit, ...] | list[PayloadOrbit],
    face: str,
    *,
    lowest: bool,
) -> PayloadOrbit:
    """Orbit with the lowest or highest median sunlit facing incidence.

    A face that never sees the Sun sorts as the highest incidence.
    """

    if not orbits:
        raise ValueError("orbits must not be empty")
    scores = []
    for orbit in orbits:
        value = orbit.median_facing_deg[face]
        if not math.isfinite(value):
            value = math.inf
        scores.append(value if lowest else -value)
    return orbits[int(np.argmin(scores))]


def near_nominal_fraction(
    orbits: tuple[PayloadOrbit, ...] | list[PayloadOrbit],
    face: str,
    nominal: PayloadOrbit,
    window_deg: float = NEAR_NOMINAL_DEG,
) -> float:
    """Share of orbits whose median incidence is within ``window_deg`` of nominal."""

    target = nominal.median_facing_deg[face]
    if not math.isfinite(target) or not orbits:
        return float("nan")
    close = 0
    for orbit in orbits:
        value = orbit.median_facing_deg[face]
        if math.isfinite(value) and abs(value - target) <= window_deg:
            close += 1
    return close / len(orbits)


def percentile_band(rows: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """10th, 50th, and 90th percentiles across orbits at each latitude bin."""

    stack = np.vstack(rows)
    return (
        _nan_percentile(stack, 10.0),
        _nan_percentile(stack, 50.0),
        _nan_percentile(stack, 90.0),
    )


def _transverse_sun(sun_body: np.ndarray) -> np.ndarray:
    sun = np.asarray(sun_body, dtype=np.float64)
    return np.linalg.norm(sun[:, :2], axis=1)


def _facing_mask(incidence_deg: np.ndarray, shadow: np.ndarray) -> np.ndarray:
    incidence = np.asarray(incidence_deg, dtype=np.float64)
    sunlit = np.asarray(shadow, dtype=np.float64) >= 0.5
    return sunlit & (incidence < FACING_LIMIT_DEG)


def _unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm < 1e-12:
        raise ValueError("vector magnitude is zero")
    return vector / norm


def _unit_rows(vectors: np.ndarray) -> np.ndarray:
    rows = np.asarray(vectors, dtype=np.float64)
    norm = np.linalg.norm(rows, axis=1)
    if np.any(~np.isfinite(norm) | (norm < 1e-12)):
        raise ValueError("vector magnitude is zero")
    return rows / norm[:, None]


def _transverse_basis(z_hat: np.ndarray, reference: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    x_hat = np.cross(reference, z_hat)
    if float(np.linalg.norm(x_hat)) < 1e-8:
        fallback = np.array([1.0, 0.0, 0.0]) if abs(float(z_hat[0])) < 0.9 else np.array([0.0, 1.0, 0.0])
        x_hat = np.cross(fallback, z_hat)
    x_hat = x_hat / np.linalg.norm(x_hat)
    y_hat = np.cross(z_hat, x_hat)
    return x_hat, y_hat


def _transverse_basis_rows(
    z_hat: np.ndarray,
    reference: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    x_hat = np.cross(reference, z_hat)
    norm = np.linalg.norm(x_hat, axis=1)
    bad = norm < 1e-8
    if np.any(bad):
        fallback = np.zeros_like(z_hat)
        use_x = np.abs(z_hat[:, 0]) < 0.9
        fallback[use_x, 0] = 1.0
        fallback[~use_x, 1] = 1.0
        x_hat = np.where(bad[:, None], np.cross(fallback, z_hat), x_hat)
        norm = np.linalg.norm(x_hat, axis=1)
    x_hat = x_hat / norm[:, None]
    y_hat = np.cross(z_hat, x_hat)
    return x_hat, y_hat


def _bin_index(latitude_deg: np.ndarray, edges: np.ndarray) -> np.ndarray:
    index = np.floor(np.asarray(latitude_deg, dtype=np.float64) / LATITUDE_BIN_DEG).astype(int)
    return np.clip(index, 0, edges.size - 2)


def _bin_median(latitude_deg: np.ndarray, values: np.ndarray, edges: np.ndarray) -> np.ndarray:
    grouped = _bin_index(latitude_deg, edges)
    out = np.full(edges.size - 1, np.nan, dtype=np.float64)
    series = np.asarray(values, dtype=np.float64)
    for bin_id in range(out.size):
        selected = series[grouped == bin_id]
        if selected.size:
            out[bin_id] = float(np.median(selected))
    return out


def _eclipse_bins(latitude_deg: np.ndarray, shadow: np.ndarray, edges: np.ndarray) -> np.ndarray:
    grouped = _bin_index(latitude_deg, edges)
    eclipsed = np.asarray(shadow, dtype=np.float64) < 0.5
    out = np.zeros(edges.size - 1, dtype=bool)
    for bin_id in range(out.size):
        selected = eclipsed[grouped == bin_id]
        if selected.size and float(np.mean(selected)) >= 0.5:
            out[bin_id] = True
    return out


def _rolling_orbit(
    t_s: np.ndarray,
    values: np.ndarray,
    period_s: float,
) -> tuple[np.ndarray, np.ndarray]:
    count = t_s.size
    median = np.full(count, np.nan, dtype=np.float64)
    p90 = np.full(count, np.nan, dtype=np.float64)
    cursor = 0
    for index in range(count):
        if t_s[-1] - t_s[index] < period_s:
            break
        if cursor < index:
            cursor = index
        limit = t_s[index] + period_s
        while cursor < count and t_s[cursor] < limit:
            cursor += 1
        window = values[index:cursor]
        median[index] = float(np.median(window))
        p90[index] = float(np.percentile(window, 90))
    return median, p90


def _first_sustained(ok: np.ndarray, t_s: np.ndarray, hold_s: float) -> int | None:
    """First index whose forward ``hold_s`` of samples are all true."""

    dt = float(np.median(np.diff(t_s)))
    hold_count = max(1, int(round(hold_s / dt)))
    if ok.size < hold_count:
        return None
    cumulative = np.cumsum(ok.astype(np.int32))
    previous = np.concatenate((np.array([0], dtype=np.int32), cumulative[:-hold_count]))
    totals = cumulative[hold_count - 1 :] - previous
    hits = np.flatnonzero(totals == hold_count)
    if hits.size == 0:
        return None
    return int(hits[0])


def _nan_percentile(stack: np.ndarray, quantile: float) -> np.ndarray:
    count = stack.shape[1]
    out = np.full(count, np.nan, dtype=np.float64)
    for index in range(count):
        column = stack[:, index]
        finite = column[np.isfinite(column)]
        if finite.size:
            out[index] = float(np.percentile(finite, quantile))
    return out


__all__ = [
    "PAYLOAD_FACES",
    "DetumbleStages",
    "OrbitCondition",
    "OrbitSlice",
    "PayloadOrbit",
    "StageSpan",
    "alignment_to_body_z_deg",
    "argument_of_latitude_deg",
    "beta_deg",
    "build_payload_orbit",
    "classify_detumble",
    "dcm_to_mrp",
    "design_orbit_period_s",
    "extreme_orbit",
    "face_incidence_deg",
    "first_revolution",
    "format_epoch",
    "last_revolution",
    "later_year_conditions",
    "latitude_grid",
    "median_facing_over_spin_deg",
    "mrp_aligning_body_z",
    "near_nominal_fraction",
    "nominal_orbit",
    "parse_epoch",
    "percentile_band",
    "raan_rate_deg_s",
    "roll_about_body_z",
    "sample_fraction_below",
    "sample_median_facing_deg",
    "slice_geometry",
    "spin_average_incidence_deg",
    "spin_fraction_below",
    "time_slice",
    "transverse_envelope_deg",
]
