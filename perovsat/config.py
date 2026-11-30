"""The PEROVSAT vehicle — numbers, not Basilisk wiring.

Run knobs (duration, timestep, ICs) live on ``RunConfig`` in run_config.py.
Change this file when the satellite changes; branch the repo if you need a
different vehicle.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sqrt, isfinite, pi

from perovsat.validation import positive, fraction, unit_vector

_DUTY_SUM_EPS = 1e-9
_INV_SQRT2 = sqrt(0.5)


# ---------------------------------------------------------------------------
# Hub / ADCS
# ---------------------------------------------------------------------------

MASS_KG = 1.2
INERTIA_KGM2 = [
    [0.002, 0.0, 0.0],
    [0.0, 0.002, 0.0],
    [0.0, 0.0, 0.001],
]
DIPOLE_BODY_AM2 = (0.0, 0.0, 0.15)

# Default initial conditions; experiments may override via RunConfig.
SIGMA_INIT = [[0.2], [-0.1], [0.3]]
OMEGA_INIT_RADS = [[0.05], [0.07], [0.02]]
EPOCH_UTC = "2026 JUN 21 12:00:00.0 (UTC)"

# Vizard reads this path on the viewer computer, not inside Basilisk's Docker
# container. This is the Windows checkout used by the current live/playback setup.
VIZARD_MODEL_PATH = "G:/basilisk-simulation/assets/spacecraft/perovsat/perovsat.obj"
# User's observed-face -> actual-body mapping: +X -> -Z, +Y -> +X,
# hence +Z -> -Y (and the opposite faces follow). Relative to the zero-
# rotation OBJ import. Vizard applies these radians as Unity Euler(y, z, -x)
# after conversion to degrees; Unity composes in Z-X-Y order.
VIZARD_MODEL_ROTATION_RAD = (-pi / 2, -pi / 2, 0.0)


# ---------------------------------------------------------------------------
# ISS-like insertion orbit (used by environment.py)
# ---------------------------------------------------------------------------

R_EARTH_KM = 6378.0
ISS_ALT_KM = 420.0
ISS_ECC = 0.0005
ISS_INC_DEG = 51.64
ISS_RAAN_DEG = 48.2
ISS_AOP_DEG = 347.8
ISS_TA_DEG = 85.3


# ---------------------------------------------------------------------------
# Power
# ---------------------------------------------------------------------------

BATTERY_CAPACITY_WH = 40.0
BATTERY_INITIAL_SOC = 0.8


@dataclass(frozen=True)
class Panel:
    n_hat: tuple[float, float, float]
    area_m2: float
    efficiency: float

    def __post_init__(self) -> None:
        unit_vector("panel normal", self.n_hat)
        positive("panel area", self.area_m2)
        fraction("panel efficiency", self.efficiency)


# Body-fixed bus arrays. Cosine incidence already zeros a face pointed away
# from the Sun; +X / +Y / -Y is the current layout.
PANELS = {
    "+X": Panel(n_hat=(1.0, 0.0, 0.0), area_m2=0.008, efficiency=0.23),
    "+Y": Panel(n_hat=(0.0, 1.0, 0.0), area_m2=0.008, efficiency=0.23),
    "-Y": Panel(n_hat=(0.0, -1.0, 0.0), area_m2=0.008, efficiency=0.23),
}


@dataclass(frozen=True)
class DeviceState:
    name: str
    power_w: float
    duty: float  # time fraction in this state; leftover duty is off at 0 W

    def __post_init__(self) -> None:
        fraction("duty", self.duty)
        if not isfinite(self.power_w) or self.power_w < 0:
            raise ValueError("device power must be finite and nonnegative")


@dataclass(frozen=True)
class Device:
    name: str
    count: int
    states: tuple[DeviceState, ...]

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 1:
            raise ValueError(f"count must be >= 1, got {self.count}")
        duty_sum = sum(s.duty for s in self.states)
        if duty_sum > 1.0 + _DUTY_SUM_EPS:
            raise ValueError(
                f"{self.name}: state duties sum to {duty_sum}, must be <= 1"
            )

    @property
    def average_power_w(self) -> float:
        return self.count * sum(s.power_w * s.duty for s in self.states)


# Design-phase loads: constant average draw, one SimplePowerSink per type.
DEVICES = (
    Device("NSLBus", 1, (DeviceState("active", 0.6, 1.0),)),
    Device(
        "OBC",
        1,
        (
            DeviceState("idle", 0.0175, 0.75),
            DeviceState("active", 0.200, 0.25),
        ),
    ),
    Device(
        "Eyestar",
        1,
        (
            DeviceState("acquire", 1.4, (4/20)),
            DeviceState("maintain", 0.574, (4/20)), # These aren't exact, but a rough approximation based on the ICD and pointing issue
            DeviceState("listen", 0.308, (12/20)),
        )
    ),
    Device(
        "IMU",
        1,
        (
            DeviceState("idle", 0.001, 0.9),
            DeviceState("active", 0.01, 0.1),
        ),
    ),
    Device(
        "SunSensor",
        2,
        (
            DeviceState("idle", 0.002, 0.9),
            DeviceState("active", 0.04, 0.1),
        ),
    ),
    Device(
        "AMU",
        16,
        (
            DeviceState("idle", 0.0, 0.9992),
            DeviceState("active", 0.5, 0.0007),
        ),
    ),
)


# ---------------------------------------------------------------------------
# Hysteresis rods (Flatley–Henretty effective-parameter design assumptions;
# installed-rod calibration and demagnetization treatment remain unverified).
# ---------------------------------------------------------------------------

ROD_LENGTH_M = 0.095
ROD_DIAMETER_M = 0.002


@dataclass(frozen=True)
class HystMaterial:
    Bs: float
    Br: float
    Hc: float
    M0: float = 0.0

    def __post_init__(self) -> None:
        positive("Bs", self.Bs)
        positive("Hc", self.Hc)
        if not isfinite(self.Br) or not 0 < self.Br < self.Bs:
            raise ValueError("Br must satisfy 0 < Br < Bs")
        if not isfinite(self.M0):
            raise ValueError("M0 must be finite")


MATERIALS = {
    "z": HystMaterial(Bs=0.75, Br=0.001, Hc=5.0, M0=0.0),
    "xy": HystMaterial(Bs=0.75, Br=0.003, Hc=15.0, M0=0.0),
}


@dataclass(frozen=True)
class Rod:
    tag: str
    axis: tuple[float, float, float]
    material: str

    def __post_init__(self) -> None:
        unit_vector("rod axis", self.axis)
        if self.material not in MATERIALS:
            raise ValueError(f"unknown rod material: {self.material}")


RODS = (
    Rod("HystRod_Z1", (0.0, 0.0, 1.0), "z"),
    Rod("HystRod_Z2", (0.0, 0.0, 1.0), "z"),
    Rod("HystRod_X1", (1.0, 0.0, 0.0), "xy"),
    Rod("HystRod_X2", (1.0, 0.0, 0.0), "xy"),
    Rod("HystRod_Y1", (0.0, 1.0, 0.0), "xy"),
    Rod("HystRod_Y2", (0.0, 1.0, 0.0), "xy"),
    Rod("HystRod_D1", (_INV_SQRT2, _INV_SQRT2, 0.0), "xy"),
    Rod("HystRod_D2", (_INV_SQRT2, -_INV_SQRT2, 0.0), "xy"),
)


def validate_vehicle() -> None:
    """Check mutable module-level settings before constructing Basilisk models."""
    positive("mass", MASS_KG)
    positive("battery capacity", BATTERY_CAPACITY_WH)
    fraction("initial SOC", BATTERY_INITIAL_SOC)
    positive("rod length", ROD_LENGTH_M)
    positive("rod diameter", ROD_DIAMETER_M)
    if len({rod.tag for rod in RODS}) != len(RODS):
        raise ValueError("rod tags must be unique")
    if len({device.name for device in DEVICES}) != len(DEVICES):
        raise ValueError("device names must be unique")
