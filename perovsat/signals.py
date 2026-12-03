"""Messages and tick order for one PEROVSAT simulation step.

Basilisk calls every scheduled model once per ``step_ns``, in descending
priority. ``Stage`` is that priority. Higher numbers run earlier. This module
does not import Basilisk; it only names the order and the messages those
models publish.

Tick, first call to last
------------------------
DYNAMICS (600)
    Spacecraft hub and the RKF45 integrator. Effector torques applied inside
    the integrator still use the inertial field cached on the previous tick.
EPHEMERIS (500)
    SPICE Sun and Earth states.
ENVIRONMENT (400)
    World Magnetic Model, then eclipse. Both see the new ephemeris.
EFFECTORS (300)
    Permanent magnet and hysteresis rods. They publish torques and refresh
    the cached field for the *next* integrator step.
POWER_NODES (200)
    Solar panels and device loads.
BATTERY (100)
    Integrates those nodes into stored energy. It must run after the nodes.
OBSERVE (50)
    Read-only derived models (face illumination, status gauges).
OUTPUT (0)
    Recorders, Vizard, and the hardware bridge. Nothing here feeds physics.

Models that share a stage run in the order they were added.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class Stage(IntEnum):
    """Execution priority on the single simulation task. Larger runs first."""

    DYNAMICS = 600
    EPHEMERIS = 500
    ENVIRONMENT = 400
    EFFECTORS = 300
    POWER_NODES = 200
    BATTERY = 100
    OBSERVE = 50
    OUTPUT = 0


@dataclass(frozen=True)
class Signals:
    """Frozen bus of messages the enabled models published.

    ``sim.py`` builds one ``Signals`` after it has wired every enabled model.
    Spacecraft and ephemeris messages are always present. ``None`` or an empty
    dict means that optional model did not run.
    """

    # SCStatesMsg. Attitude and rate of the hub.
    sc_state: Any
    # SpicePlanetStateMsg for the Sun and the Earth.
    sun_state: Any
    earth_state: Any
    # Gravity-factory epoch message. The magnetic model reads it.
    epoch_msg: Any
    # SPICE name Vizard uses to draw the Sun line.
    sun_display_name: str = "sun"

    # MagneticFieldMsg. Present when the World Magnetic Model is on.
    mag_field: Any | None = None
    # EclipseMsg. Present when eclipse is required (see Config.needs_eclipse).
    eclipse: Any | None = None
    # CmdTorqueBodyMsg from the permanent magnet, if that effector is on.
    pm_torque: Any | None = None
    # CmdTorqueBodyMsg keyed by rod tag.
    rod_torques: dict[str, Any] = field(default_factory=dict)
    # Hysteresis debug message keyed by rod tag.
    rod_hysteresis: dict[str, Any] = field(default_factory=dict)
    # PowerStorageStatusMsg.
    battery: Any | None = None
    # Storage capacity in joules (watt-seconds), which is Wh * 3600.
    battery_capacity_ws: float | None = None
    # Panel power messages keyed by face name ("+X", "+Y", "-Y", ...).
    panels: dict[str, Any] = field(default_factory=dict)
    # Device load messages keyed by device name.
    sinks: dict[str, Any] = field(default_factory=dict)


__all__ = ["Signals", "Stage"]
