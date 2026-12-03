"""PEROVSAT run configuration.

One flat (at most 2 levels deep), frozen tree describes the vehicle, orbit,
initial state, physics models, and time grid. Nothing here imports Basilisk or
NumPy, so a config can be built and checked on any machine.

Physical defaults live in :mod:`perovsat.defaults`. Every dataclass is frozen
and hashable. Only non-obvious physics and time-grid invariants are validated
on construction, raising :class:`ConfigError` for invalid values.

Units: lengths in meters except ``r_earth_km`` and ``altitude_km`` (km); orbit
angles in degrees; body rate in radians; mass in kg; inertia in kg·m²; magnetic
dipole in A·m²; ``Bs``/``Br`` in tesla; ``Hc``/``M0`` in A/m; power in watts;
battery capacity in watt-hours; time in seconds (mapped to Basilisk's integer
nanosecond grid via :func:`sec_to_ns`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite

from perovsat import defaults


class ConfigError(ValueError):
    """Invalid configuration."""


def sec_to_ns(seconds: float) -> int:
    """Convert positive seconds to Basilisk's integer nanosecond clock."""
    if not isfinite(seconds) or seconds <= 0.0:
        raise ConfigError(f"seconds must be finite and > 0, got {seconds!r}")
    nanoseconds = round(seconds * 1_000_000_000)
    if nanoseconds < 1:
        raise ConfigError(f"seconds must be >= 1 ns, got {nanoseconds} ns from {seconds!r}")
    return int(nanoseconds)


Vec3 = tuple[float, float, float]
_DUTY_SUM_EPS = 1e-9


@dataclass(frozen=True)
class OrbitConfig:
    """Classical Keplerian elements of the insertion orbit (angles in degrees)."""

    r_earth_km: float = defaults.ORBIT_R_EARTH_KM
    altitude_km: float = defaults.ORBIT_ALTITUDE_KM
    eccentricity: float = defaults.ORBIT_ECCENTRICITY
    inclination_deg: float = defaults.ORBIT_INCLINATION_DEG
    raan_deg: float = defaults.ORBIT_RAAN_DEG
    aop_deg: float = defaults.ORBIT_AOP_DEG
    true_anomaly_deg: float = defaults.ORBIT_TRUE_ANOMALY_DEG


@dataclass(frozen=True)
class VehicleConfig:
    """Rigid hub. Inertia is about the center of mass, in the body frame (kg·m²)."""

    mass_kg: float = defaults.MASS_KG
    inertia_kgm2: tuple[Vec3, ...] = defaults.INERTIA_KGM2


@dataclass(frozen=True)
class InitialStateConfig:
    """State at ``epoch_utc``. Attitude is MRPs; rates are body-frame rad/s."""

    epoch_utc: str = defaults.EPOCH_UTC
    sigma_bn: Vec3 = defaults.INITIAL_SIGMA_BN
    omega_b_rad_s: Vec3 = defaults.INITIAL_OMEGA_B_RAD_S


@dataclass(frozen=True)
class HystMaterial:
    """As-installed Flatley-Henretty parameters (Bs/Br in T, Hc/M0 in A/m)."""

    Bs: float
    Br: float
    Hc: float
    M0: float = 0.0

    def __post_init__(self) -> None:
        if not (0.0 < self.Br < self.Bs):
            raise ConfigError(f"Br: must satisfy 0 < Br < Bs, got Br={self.Br} Bs={self.Bs}")
        if not (self.Hc > 0.0):
            raise ConfigError(f"Hc: must be > 0, got {self.Hc!r}")


@dataclass(frozen=True)
class RodSpec:
    """One rod. ``axis`` is a body-frame unit vector."""

    tag: str
    axis: Vec3
    material: HystMaterial


HYST_MATERIAL_Z = HystMaterial(*defaults.HYST_MATERIAL_Z_PARAMS)
HYST_MATERIAL_XY = HystMaterial(*defaults.HYST_MATERIAL_XY_PARAMS)
_HYST_MATERIALS = {"Z": HYST_MATERIAL_Z, "XY": HYST_MATERIAL_XY}

DEFAULT_RODS: tuple[RodSpec, ...] = tuple(
    RodSpec(tag, axis, _HYST_MATERIALS[mat_key])
    for tag, axis, mat_key in defaults.RODS
)


@dataclass(frozen=True)
class HysteresisRodsConfig:
    """Passive hysteresis rods."""

    length_m: float = defaults.ROD_LENGTH_M
    diameter_m: float = defaults.ROD_DIAMETER_M
    rods: tuple[RodSpec, ...] = DEFAULT_RODS


@dataclass(frozen=True)
class PanelSpec:
    """One body-fixed solar array. ``n_hat`` points out of the panel face."""

    name: str
    n_hat: Vec3
    area_m2: float
    efficiency: float


DEFAULT_PANELS: tuple[PanelSpec, ...] = tuple(
    PanelSpec(name, n_hat, area_m2, efficiency)
    for name, n_hat, area_m2, efficiency in defaults.PANELS
)


@dataclass(frozen=True)
class DeviceState:
    """One operating state of a device; leftover duty draws 0 W."""

    name: str
    power_w: float
    duty: float


@dataclass(frozen=True)
class DeviceSpec:
    """A constant average load. ``count`` copies share the same states."""

    name: str
    count: int
    states: tuple[DeviceState, ...]

    def __post_init__(self) -> None:
        duty_sum = sum(state.duty for state in self.states)
        if duty_sum > 1.0 + _DUTY_SUM_EPS:
            raise ConfigError(f"states: duties sum to {duty_sum:.12g}, must be <= 1")

    @property
    def average_power_w(self) -> float:
        return self.count * sum(state.power_w * state.duty for state in self.states)


DEFAULT_DEVICES: tuple[DeviceSpec, ...] = tuple(
    DeviceSpec(
        name,
        count,
        tuple(DeviceState(s_name, power_w, duty) for s_name, power_w, duty in states),
    )
    for name, count, states in defaults.DEVICES
)


@dataclass(frozen=True)
class PowerConfig:
    """Panels, constant loads, and one battery (capacity in Wh, SOC in [0, 1])."""

    battery_capacity_wh: float = defaults.BATTERY_CAPACITY_WH
    initial_soc: float = defaults.INITIAL_SOC
    panels: tuple[PanelSpec, ...] = DEFAULT_PANELS
    devices: tuple[DeviceSpec, ...] = DEFAULT_DEVICES

    def __post_init__(self) -> None:
        if not (self.battery_capacity_wh > 0.0):
            raise ConfigError(f"battery_capacity_wh: must be > 0, got {self.battery_capacity_wh!r}")
        if not (0.0 <= self.initial_soc <= 1.0):
            raise ConfigError(f"initial_soc: must be in [0, 1], got {self.initial_soc!r}")


@dataclass(frozen=True)
class PaceConfig:
    """Wall-clock pacing."""

    factor: float = defaults.PACE_FACTOR
    max_lag_s: float = defaults.PACE_MAX_LAG_S

    def __post_init__(self) -> None:
        if not (self.factor > 0.0):
            raise ConfigError(f"time.pace.factor: must be > 0, got {self.factor!r}")


@dataclass(frozen=True)
class TimeConfig:
    """Task step, optional stop time, and optional wall-clock pacing."""

    step_s: float = defaults.STEP_S
    duration_s: float | None = defaults.DURATION_S
    pace: PaceConfig | None = None

    def __post_init__(self) -> None:
        step_ns = sec_to_ns(self.step_s)
        if self.duration_s is not None:
            duration_ns = sec_to_ns(self.duration_s)
            if duration_ns < step_ns or duration_ns % step_ns != 0:
                raise ConfigError(
                    f"time.duration_s ({self.duration_s} s) must be a positive multiple of time.step_s ({self.step_s} s)"
                )

    @property
    def step_ns(self) -> int:
        return sec_to_ns(self.step_s)

    @property
    def duration_ns(self) -> int | None:
        return None if self.duration_s is None else sec_to_ns(self.duration_s)


@dataclass(frozen=True)
class Config:
    """A complete PEROVSAT vehicle, orbit, physics, and time configuration."""

    name: str = "perovsat"
    vehicle: VehicleConfig = field(default_factory=VehicleConfig)
    orbit: OrbitConfig = field(default_factory=OrbitConfig)
    initial: InitialStateConfig = field(default_factory=InitialStateConfig)
    permanent_magnet: Vec3 | None = defaults.MAGNET_DIPOLE_AM2
    hysteresis_rods: HysteresisRodsConfig | None = field(default_factory=HysteresisRodsConfig)
    power: PowerConfig | None = field(default_factory=PowerConfig)
    wmm: bool = False
    eclipse: bool = False
    time: TimeConfig = field(default_factory=TimeConfig)

    def needs_wmm(self) -> bool:
        """True when WMM is explicitly enabled or any magnetic effector is enabled."""
        return self.wmm or self.permanent_magnet is not None or self.hysteresis_rods is not None

    def needs_eclipse(self) -> bool:
        """True when eclipse is explicitly enabled or power is enabled."""
        return self.eclipse or self.power is not None


__all__ = [
    "Config",
    "ConfigError",
    "DEFAULT_DEVICES",
    "DEFAULT_PANELS",
    "DEFAULT_RODS",
    "DeviceSpec",
    "DeviceState",
    "HYST_MATERIAL_XY",
    "HYST_MATERIAL_Z",
    "HystMaterial",
    "HysteresisRodsConfig",
    "InitialStateConfig",
    "OrbitConfig",
    "PaceConfig",
    "PanelSpec",
    "PowerConfig",
    "RodSpec",
    "TimeConfig",
    "Vec3",
    "VehicleConfig",
    "sec_to_ns",
]
