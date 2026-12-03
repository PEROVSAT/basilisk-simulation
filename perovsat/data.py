"""Telemetry data containers.

Pure NumPy; this module never imports Basilisk. Sink series are positive loads.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from perovsat.observations.imu import RAD_S_PER_RPM


@dataclass(frozen=True, eq=False)
class AttitudeData:
    """Spacecraft state samples. Rates are rad/s; ``omega_deg`` is deg/s."""

    t: np.ndarray
    sigma_BN: np.ndarray
    omega_B: np.ndarray
    r_BN_N: np.ndarray
    v_BN_N: np.ndarray

    @property
    def omega_deg(self) -> np.ndarray:
        return np.degrees(np.asarray(self.omega_B, dtype=np.float64))

    @property
    def omega_mag(self) -> np.ndarray:
        omega = np.atleast_2d(np.asarray(self.omega_B, dtype=np.float64))
        return np.linalg.norm(omega, axis=1)

    @property
    def omega_mag_deg(self) -> np.ndarray:
        return np.degrees(self.omega_mag)


@dataclass(frozen=True, eq=False)
class MagData:
    """Inertial magnetic field samples, in tesla."""

    t: np.ndarray
    B_N: np.ndarray

    @property
    def B_mag(self) -> np.ndarray:
        field = np.atleast_2d(np.asarray(self.B_N, dtype=np.float64))
        return np.linalg.norm(field, axis=1)


@dataclass(frozen=True, eq=False)
class EclipseData:
    """Eclipse illumination. ``shadow_factor`` is 1 in sunlight and 0 in umbra."""

    t: np.ndarray
    shadow_factor: np.ndarray

    @property
    def eclipsed(self) -> np.ndarray:
        return np.asarray(self.shadow_factor) < 0.5


@dataclass(frozen=True, eq=False)
class RodData:
    """One hysteresis rod: body torque (N·m), axial H and M (A/m)."""

    tag: str
    torque_B: np.ndarray
    H: np.ndarray
    M: np.ndarray


@dataclass(frozen=True, eq=False)
class PmacData:
    """Permanent-magnet torque plus one ``RodData`` per rod tag.

    ``perm_magnet_torque`` is zeros when the vehicle has rods but no magnet.
    """

    t: np.ndarray
    perm_magnet_torque: np.ndarray
    rods: dict[str, RodData]


@dataclass(frozen=True, eq=False)
class PowerData:
    """Battery and node power.

    ``panels`` are generated watts. ``sinks`` are positive loads (the
    recorder publishes consumption as negative ``netPower``). ``capacity_ws``
    is the battery capacity in joules. ``shadow_factor`` is present when the
    eclipse message was recorded with the power channel.
    """

    t: np.ndarray
    stored_ws: np.ndarray
    capacity_ws: float
    panels: dict[str, np.ndarray]
    sinks: dict[str, np.ndarray]
    shadow_factor: np.ndarray | None = None

    @property
    def soc(self) -> np.ndarray:
        return np.asarray(self.stored_ws, dtype=np.float64) / float(self.capacity_ws)

    @property
    def generation_w(self) -> np.ndarray:
        return _sum_series(self.panels, len(self.t))

    @property
    def consumption_w(self) -> np.ndarray:
        return _sum_series(self.sinks, len(self.t))

    @property
    def net_w(self) -> np.ndarray:
        return self.generation_w - self.consumption_w

    @property
    def eclipsed(self) -> np.ndarray | None:
        if self.shadow_factor is None:
            return None
        return np.asarray(self.shadow_factor) < 0.5


@dataclass(frozen=True, eq=False)
class SunData:
    """Inertial Sun position in meters, same frame as spacecraft position."""

    t: np.ndarray
    r_SN_N: np.ndarray


@dataclass(frozen=True, eq=False)
class FacesData:
    """Per-face illumination in ``[0, 1]`` and irradiance in W/m²."""

    t: np.ndarray
    illumination: dict[str, np.ndarray]
    irradiance_w_m2: dict[str, np.ndarray]


@dataclass(frozen=True, eq=False)
class ImuData:
    """Body-frame IMU truth. ``gyro_rpm`` is ``gyro_rad_s / RAD_S_PER_RPM``."""

    t: np.ndarray
    time_ns: np.ndarray
    gyro_rad_s: np.ndarray
    accel_m_s2: np.ndarray

    @property
    def gyro_rpm(self) -> np.ndarray:
        return np.asarray(self.gyro_rad_s, dtype=np.float64) / RAD_S_PER_RPM


def _sum_series(series: dict[str, np.ndarray], n: int) -> np.ndarray:
    total = np.zeros(n, dtype=np.float64)
    for values in series.values():
        total += np.ravel(np.asarray(values, dtype=np.float64))
    return total


__all__ = [
    "AttitudeData",
    "EclipseData",
    "FacesData",
    "ImuData",
    "MagData",
    "PmacData",
    "PowerData",
    "RodData",
    "SunData",
]
