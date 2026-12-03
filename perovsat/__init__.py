"""PEROVSAT vehicle simulation.

``perovsat.config`` and ``perovsat.observations`` stay Basilisk-free so they can
be imported without a Basilisk install. ``perovsat.sim`` and Basilisk outputs
import Basilisk directly and are loaded lazily on attribute access here.
"""

from __future__ import annotations

from perovsat.config import (
    Config,
    ConfigError,
    DeviceSpec,
    DeviceState,
    HystMaterial,
    HysteresisRodsConfig,
    InitialStateConfig,
    OrbitConfig,
    PaceConfig,
    PanelSpec,
    PowerConfig,
    RodSpec,
    TimeConfig,
    VehicleConfig,
)
from perovsat.pacer import PaceStats
from perovsat.signals import Signals, Stage

_SIM_EXPORTS = frozenset({"RunResult", "Simulation", "run"})


def __getattr__(name: str):
    if name in _SIM_EXPORTS:
        from perovsat import sim

        return getattr(sim, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "Config",
    "ConfigError",
    "DeviceSpec",
    "DeviceState",
    "HystMaterial",
    "HysteresisRodsConfig",
    "InitialStateConfig",
    "OrbitConfig",
    "PaceConfig",
    "PaceStats",
    "PanelSpec",
    "PowerConfig",
    "RodSpec",
    "RunResult",
    "Signals",
    "Simulation",
    "Stage",
    "TimeConfig",
    "VehicleConfig",
    "run",
]
