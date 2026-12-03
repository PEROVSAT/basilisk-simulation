"""Solar panels, constant loads, and the battery.

Panel output is generated power. A sink's ``nodePowerOut`` is negative watts,
which is how Basilisk marks consumption. Battery storage is in joules
(watt-seconds). ``sim.py`` schedules these models; this module only wires them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from Basilisk.simulation import simpleBattery, simplePowerSink, simpleSolarPanel

from perovsat.config import PowerConfig


@dataclass(frozen=True)
class PowerAssembly:
    """One battery fed by every panel and device sink."""

    panels: dict[str, simpleSolarPanel.SimpleSolarPanel]
    sinks: dict[str, simplePowerSink.SimplePowerSink]
    battery: simpleBattery.SimpleBattery
    capacity_ws: float


def build_power(
    cfg: PowerConfig,
    *,
    sc_state: Any,
    sun_state: Any,
    eclipse_msg: Any,
) -> PowerAssembly:
    """Connect the configured panels and loads to one battery.

    ``eclipse_msg`` is the illumination message (``Eclipse.eclipseOutMsgs[0]``).
    ``capacity_ws`` is ``battery_capacity_wh * 3600`` joules.
    """
    capacity_ws = cfg.battery_capacity_wh * 3600.0

    panels: dict[str, simpleSolarPanel.SimpleSolarPanel] = {}
    for spec in cfg.panels:
        panel = simpleSolarPanel.SimpleSolarPanel()
        panel.ModelTag = f"SolarPanel_{spec.name}"
        panel.setPanelParameters(list(spec.n_hat), spec.area_m2, spec.efficiency)
        panel.stateInMsg.subscribeTo(sc_state)
        panel.sunInMsg.subscribeTo(sun_state)
        panel.sunEclipseInMsg.subscribeTo(eclipse_msg)
        panels[spec.name] = panel

    sinks: dict[str, simplePowerSink.SimplePowerSink] = {}
    for dev in cfg.devices:
        sink = simplePowerSink.SimplePowerSink()
        sink.ModelTag = f"Sink_{dev.name}"
        # Negative watts: Basilisk power nodes treat a load as power leaving the node.
        sink.nodePowerOut = -dev.average_power_w
        sinks[dev.name] = sink

    battery = simpleBattery.SimpleBattery()
    battery.ModelTag = "Battery"
    battery.storageCapacity = capacity_ws
    battery.storedCharge_Init = capacity_ws * cfg.initial_soc
    for panel in panels.values():
        battery.addPowerNodeToModel(panel.nodePowerOutMsg)
    for sink in sinks.values():
        battery.addPowerNodeToModel(sink.nodePowerOutMsg)

    return PowerAssembly(
        panels=panels,
        sinks=sinks,
        battery=battery,
        capacity_ws=capacity_ws,
    )
