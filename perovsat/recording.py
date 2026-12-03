"""Composable per-subsystem telemetry recorders.

This module never imports Basilisk. Each ``record_*`` helper validates the
sampling period and required signals on ``sim``, attaches the underlying
Basilisk recorder(s) via ``sim.record`` (automatically deduplicated by
``Simulation.record``), and returns a :class:`RecordHandle` whose ``.read()``
method extracts the typed ``*Data`` container after the run.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

import numpy as np

from perovsat.config import ConfigError, sec_to_ns
from perovsat.data import (
    AttitudeData,
    EclipseData,
    FacesData,
    ImuData,
    MagData,
    PmacData,
    PowerData,
    RodData,
    SunData,
)
from perovsat.observations.faces import compute_face_series
from perovsat.observations.imu import extract_imu_series

T = TypeVar("T")


@dataclass(frozen=True)
class RecordHandle(Generic[T]):
    """Handle to one recorded subsystem; call :meth:`read` after ``sim.run()``."""

    _reader: Callable[[], T]

    def read(self) -> T:
        """Read and return the recorded telemetry container."""
        return self._reader()


def _period_ns(sim: Any, every_s: float) -> int:
    try:
        period = sec_to_ns(every_s)
    except ConfigError as exc:
        raise ConfigError(f"recording.every_s: {exc}") from exc
    if period < sim.step_ns or period % sim.step_ns != 0:
        raise ConfigError(
            f"recording.every_s ({every_s} s) must be an integer multiple of "
            f"time.step_s ({sim.step_ns * 1e-9} s)"
        )
    return period


def _times_ns(rec: Any) -> np.ndarray:
    times_ns = np.array(rec.times(), dtype=np.int64, copy=True)
    if times_ns.size == 0:
        raise ValueError("simulation produced no samples")
    return times_ns


def _vec(values: Any) -> np.ndarray:
    return np.array(values, dtype=np.float64, copy=True)


def _col(values: Any) -> np.ndarray:
    return np.ravel(np.array(values, dtype=np.float64, copy=True))


def record_attitude(sim: Any, *, every_s: float = 1.0) -> RecordHandle[AttitudeData]:
    """Record spacecraft attitude, rate, position, and velocity."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.sc_state is None:
        raise ValueError("attitude recording requires signals.sc_state")
    sc = sim.record(signals.sc_state, period)

    def _read() -> AttitudeData:
        times_s = _times_ns(sc).astype(np.float64) * 1e-9
        return AttitudeData(
            times_s,
            _vec(sc.sigma_BN),
            _vec(sc.omega_BN_B),
            _vec(sc.r_BN_N),
            _vec(sc.v_BN_N),
        )

    return RecordHandle(_read)


def record_mag(sim: Any, *, every_s: float = 1.0) -> RecordHandle[MagData]:
    """Record the inertial magnetic field."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.mag_field is None:
        raise ValueError(
            "MAG recording requires signals.mag_field "
            "(enable Config(wmm=True), permanent_magnet, or hysteresis_rods)"
        )
    mag = sim.record(signals.mag_field, period)

    def _read() -> MagData:
        times_s = _times_ns(mag).astype(np.float64) * 1e-9
        return MagData(times_s, _vec(mag.magField_N))

    return RecordHandle(_read)


def record_eclipse(sim: Any, *, every_s: float = 1.0) -> RecordHandle[EclipseData]:
    """Record eclipse shadow factor."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.eclipse is None:
        raise ValueError(
            "eclipse recording requires signals.eclipse "
            "(enable Config(eclipse=True) or power)"
        )
    ecl = sim.record(signals.eclipse, period)

    def _read() -> EclipseData:
        times_s = _times_ns(ecl).astype(np.float64) * 1e-9
        return EclipseData(times_s, _col(ecl.shadowFactor))

    return RecordHandle(_read)


def record_pmac(sim: Any, *, every_s: float = 1.0) -> RecordHandle[PmacData]:
    """Record permanent-magnet torque and hysteresis-rod torques/H/M."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    torques = signals.rod_torques
    hysteresis = signals.rod_hysteresis
    if set(torques) != set(hysteresis):
        raise ValueError("rod torque and hysteresis message tags differ")
    if signals.pm_torque is None and not torques:
        raise ValueError(
            "PMAC recording requires a permanent magnet or hysteresis rods"
        )

    pm = sim.record(signals.pm_torque, period) if signals.pm_torque is not None else None
    rod_torque = {
        tag: sim.record(msg, period) for tag, msg in torques.items()
    }
    rod_hyst = {
        tag: sim.record(msg, period) for tag, msg in hysteresis.items()
    }

    def _read() -> PmacData:
        ref = pm if pm is not None else next(iter(rod_torque.values()))
        times_ns = _times_ns(ref)
        n = int(times_ns.size)
        times_s = times_ns.astype(np.float64) * 1e-9
        torque = (
            np.zeros((n, 3), dtype=np.float64)
            if pm is None
            else _vec(pm.torqueRequestBody)
        )
        rods = {
            tag: RodData(
                tag,
                _vec(rod_torque[tag].torqueRequestBody),
                _col(rod_hyst[tag].H),
                _col(rod_hyst[tag].M),
            )
            for tag in sorted(rod_torque)
        }
        return PmacData(times_s, torque, rods)

    return RecordHandle(_read)


def record_power(sim: Any, *, every_s: float = 1.0) -> RecordHandle[PowerData]:
    """Record battery storage, solar panel generation, and device loads."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    capacity = signals.battery_capacity_ws
    if signals.battery is None:
        raise ValueError(
            "POWER recording requires signals.battery "
            "(enable Config(power=...))"
        )
    if capacity is None or not math.isfinite(float(capacity)) or float(capacity) <= 0:
        raise ValueError("POWER recording requires a positive signals.battery_capacity_ws")

    battery = sim.record(signals.battery, period)
    panels = {
        name: sim.record(msg, period) for name, msg in signals.panels.items()
    }
    sinks = {
        name: sim.record(msg, period) for name, msg in signals.sinks.items()
    }
    ecl = sim.record(signals.eclipse, period) if signals.eclipse is not None else None
    capacity_ws = float(capacity)

    def _read() -> PowerData:
        times_s = _times_ns(battery).astype(np.float64) * 1e-9
        stored = _col(battery.storageLevel)
        panel_series = {name: _col(rec.netPower) for name, rec in panels.items()}
        # SimplePowerSink publishes negative watts. Record the positive load.
        sink_series = {name: -_col(rec.netPower) for name, rec in sinks.items()}
        shadow = _col(ecl.shadowFactor) if ecl is not None else None
        return PowerData(times_s, stored, capacity_ws, panel_series, sink_series, shadow)

    return RecordHandle(_read)


def record_sun(sim: Any, *, every_s: float = 1.0) -> RecordHandle[SunData]:
    """Record the inertial Sun position used for illumination geometry."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.sun_state is None:
        raise ValueError("sun recording requires signals.sun_state")
    sun = sim.record(signals.sun_state, period)

    def _read() -> SunData:
        times_s = _times_ns(sun).astype(np.float64) * 1e-9
        return SunData(times_s, _vec(sun.PositionVector))

    return RecordHandle(_read)


def record_faces(sim: Any, *, every_s: float = 1.0) -> RecordHandle[FacesData]:
    """Record per-face solar illumination and irradiance."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.sc_state is None:
        raise ValueError("face recording requires signals.sc_state")
    if signals.sun_state is None:
        raise ValueError("face recording requires signals.sun_state")
    if signals.eclipse is None:
        raise ValueError(
            "face recording requires signals.eclipse "
            "(enable Config(eclipse=True) or power)"
        )

    sc = sim.record(signals.sc_state, period)
    sun = sim.record(signals.sun_state, period)
    ecl = sim.record(signals.eclipse, period)

    def _read() -> FacesData:
        times_s = _times_ns(sc).astype(np.float64) * 1e-9
        shadow = _col(ecl.shadowFactor)
        illumination, irradiance = compute_face_series(
            _vec(sc.r_BN_N),
            _vec(sc.sigma_BN),
            _vec(sun.PositionVector),
            shadow,
        )
        return FacesData(times_s, illumination, irradiance)

    return RecordHandle(_read)


def record_imu(sim: Any, *, every_s: float = 1.0) -> RecordHandle[ImuData]:
    """Record body-frame IMU gyro and specific-force truth."""
    period = _period_ns(sim, every_s)
    signals = sim.signals
    if signals.sc_state is None:
        raise ValueError("IMU recording requires signals.sc_state")
    sc = sim.record(signals.sc_state, period)

    def _read() -> ImuData:
        times_ns = _times_ns(sc)
        times_s = times_ns.astype(np.float64) * 1e-9
        # Tick 0 specific force is NaN in Basilisk. extract_imu_series zeros
        # that row and then requires every remaining sample to be finite.
        gyro, specific_force = extract_imu_series(
            _vec(sc.omega_BN_B),
            _vec(sc.nonConservativeAccelpntB_B),
            times_ns,
        )
        return ImuData(times_s, times_ns, gyro, specific_force)

    return RecordHandle(_read)


__all__ = [
    "AttitudeData",
    "EclipseData",
    "FacesData",
    "ImuData",
    "MagData",
    "PmacData",
    "PowerData",
    "RecordHandle",
    "RodData",
    "SunData",
    "record_attitude",
    "record_eclipse",
    "record_faces",
    "record_imu",
    "record_mag",
    "record_pmac",
    "record_power",
    "record_sun",
]
