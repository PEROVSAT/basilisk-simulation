"""One PEROVSAT simulation, read top to bottom.

1. ``Simulation`` creates one Basilisk process and task, then keeps every SWIG
   wrapper alive with ``add``, ``keep``, and ``record``.
2. ``_build_models`` schedules each physical model at its named ``Stage``.
3. Callers attach recorders, Vizard, or the hardware bridge directly to
   ``Simulation`` before calling ``run``.
4. ``run`` initializes, steps (paced or unpaced), and returns ``RunResult``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Literal

from Basilisk.utilities import SimulationBaseClass

from perovsat.config import Config, PaceConfig
from perovsat.models.environment import build_eclipse, build_wmm
from perovsat.models.magnetics import build_magnetics
from perovsat.models.power import build_power
from perovsat.models.spacecraft import build_spacecraft
from perovsat.pacer import Pacer, PaceStats
from perovsat.signals import Signals, Stage

# Open unpaced runs return to Python this many steps so stop_event is polled.
_UNPACED_CHUNK_STEPS = 100


@dataclass(frozen=True)
class RunResult:
    """Outcome of one ``run``. Failures raise exceptions rather than returning a result."""

    status: Literal["complete", "interrupted"]
    sim_time_s: float
    config: Config
    pacer: PaceStats | None = None
    wall_elapsed_s: float = 0.0


class Simulation:
    """The Basilisk task, its message bus, and the wrappers that must stay alive.

    Hold a ``Simulation`` to attach recorders or custom models before calling
    ``run``. Each instance executes once.
    """

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._owners: list[Any] = []
        self._recorders: dict[tuple[int, int], Any] = {}
        self._started = False
        self.spacecraft: Any = None
        self._pacer = Pacer(cfg.time.pace) if cfg.time.pace is not None else None

        self.bsk = SimulationBaseClass.SimBaseClass()
        self.bsk.SetProgressBar(cfg.time.pace is None)
        self.task = "simTask"
        process = self.bsk.CreateNewProcess("simProcess")
        task = self.bsk.CreateNewTask(self.task, cfg.time.step_ns)
        process.addTask(task)
        self.keep(process, task)

        self.signals = self._build_models()

    @property
    def step_ns(self) -> int:
        return self.cfg.time.step_ns

    @property
    def duration_ns(self) -> int | None:
        return self.cfg.time.duration_ns

    @property
    def pace(self) -> PaceConfig | None:
        return self.cfg.time.pace

    def add(self, model: Any, stage: Stage, *, name: str | None = None) -> Any:
        """Schedule ``model`` at ``stage`` and retain its Python wrapper."""
        if name is not None:
            model.ModelTag = name
        self.bsk.AddModelToTask(self.task, model, int(stage))
        self._owners.append(model)
        return model

    def keep(self, *objs: Any) -> None:
        """Retain wrappers Basilisk points at but does not schedule."""
        self._owners.extend(objs)

    def record(self, msg: Any, period_ns: int) -> Any:
        """Record ``msg`` every ``period_ns`` at :attr:`Stage.OUTPUT`, deduplicated."""
        period = int(period_ns)
        key = (id(msg), period)
        existing = self._recorders.get(key)
        if existing is not None:
            return existing
        recorder = self.add(msg.recorder(period), Stage.OUTPUT)
        self._recorders[key] = recorder
        return recorder

    def _build_models(self) -> Signals:
        """Schedule the vehicle. Shared stages run in the order they are added."""
        cfg = self.cfg
        sc = build_spacecraft(cfg.vehicle, cfg.orbit, cfg.initial)
        self.spacecraft = self.add(sc.spacecraft, Stage.DYNAMICS)
        self.add(sc.spice, Stage.EPHEMERIS)
        self.keep(sc.integrator, sc.grav_factory)

        wmm = None
        if cfg.needs_wmm():
            wmm = self.add(
                build_wmm(sc.sc_state, sc.earth_state, sc.epoch_msg),
                Stage.ENVIRONMENT,
            )
        ecl = None
        if cfg.needs_eclipse():
            ecl = self.add(
                build_eclipse(sc.sc_state, sc.sun_state, sc.earth_state),
                Stage.ENVIRONMENT,
            )

        pm_torque = None
        rod_torques: dict[str, Any] = {}
        rod_hysteresis: dict[str, Any] = {}
        if cfg.permanent_magnet is not None or cfg.hysteresis_rods is not None:
            assert wmm is not None
            mag = build_magnetics(
                cfg.permanent_magnet,
                cfg.hysteresis_rods,
                sc.spacecraft,
                wmm.envOutMsgs[0],
            )
            if mag.magnet is not None:
                self.add(mag.magnet, Stage.EFFECTORS)
                pm_torque = mag.magnet.cmdTorqueOutMsg
            for tag, rod in mag.rods.items():
                self.add(rod, Stage.EFFECTORS)
                rod_torques[tag] = rod.torqueLogOutMsg
                rod_hysteresis[tag] = rod.hysteresisDebugOutMsg

        battery = None
        capacity = None
        panels: dict[str, Any] = {}
        sinks: dict[str, Any] = {}
        if cfg.power is not None:
            if ecl is None:
                raise RuntimeError("power requires the eclipse model")
            pwr = build_power(
                cfg.power,
                sc_state=sc.sc_state,
                sun_state=sc.sun_state,
                eclipse_msg=ecl.eclipseOutMsgs[0],
            )
            for name, panel in pwr.panels.items():
                self.add(panel, Stage.POWER_NODES)
                panels[name] = panel.nodePowerOutMsg
            for name, sink in pwr.sinks.items():
                self.add(sink, Stage.POWER_NODES)
                sinks[name] = sink.nodePowerOutMsg
            self.add(pwr.battery, Stage.BATTERY)
            battery = pwr.battery.batPowerOutMsg
            capacity = pwr.capacity_ws

        return Signals(
            sc_state=sc.sc_state,
            sun_state=sc.sun_state,
            earth_state=sc.earth_state,
            epoch_msg=sc.epoch_msg,
            sun_display_name=sc.sun_display_name,
            mag_field=None if wmm is None else wmm.envOutMsgs[0],
            eclipse=None if ecl is None else ecl.eclipseOutMsgs[0],
            pm_torque=pm_torque,
            rod_torques=rod_torques,
            rod_hysteresis=rod_hysteresis,
            battery=battery,
            battery_capacity_ws=capacity,
            panels=panels,
            sinks=sinks,
        )

    def run(self, *, stop_event: threading.Event | None = None) -> RunResult:
        """Initialize, step to the stop time or ``stop_event``, and return the outcome."""
        if self._started:
            raise RuntimeError("simulation instances support one run; create a new instance")
        self._started = True

        stop = stop_event if stop_event is not None else threading.Event()
        status: Literal["complete", "interrupted"] = "complete"
        current_ns = 0
        started = time.perf_counter()
        try:
            if stop.is_set():
                status = "interrupted"
            else:
                self.bsk.InitializeSimulation()

                if self._pacer is not None:
                    self._pacer.start()
                    if not stop.is_set():
                        current_ns = self._execute_to(0)
                    while not stop.is_set() and not self._at_end(current_ns):
                        next_ns = current_ns + self.cfg.time.step_ns
                        if not self._pacer.wait_until(next_ns, stop_event=stop):
                            break
                        if stop.is_set():
                            break
                        current_ns = self._execute_to(next_ns)
                else:
                    if self.cfg.time.duration_ns is not None:
                        current_ns = self._execute_to(self.cfg.time.duration_ns)
                    else:
                        while not stop.is_set():
                            current_ns = self._execute_to(
                                current_ns + _UNPACED_CHUNK_STEPS * self.cfg.time.step_ns
                            )

                if stop.is_set() and not self._at_end(current_ns):
                    status = "interrupted"
        except KeyboardInterrupt:
            status = "interrupted"

        if self._pacer is not None:
            print(self._pacer.summary())

        return RunResult(
            status=status,
            sim_time_s=current_ns * 1e-9,
            config=self.cfg,
            pacer=None if self._pacer is None else self._pacer.stats(),
            wall_elapsed_s=time.perf_counter() - started,
        )

    def _execute_to(self, target_ns: int) -> int:
        """Advance the task through ``target_ns`` and return that clock."""
        target_ns = int(target_ns)
        self.bsk.ConfigureStopTime(target_ns)
        self.bsk.ExecuteSimulation()
        current_ns = int(self.bsk.TotalSim.CurrentNanos)
        if current_ns != target_ns:
            raise RuntimeError(
                f"simulation stopped at {current_ns} ns, expected {target_ns} ns"
            )
        return current_ns

    def _at_end(self, current_ns: int) -> bool:
        duration_ns = self.cfg.time.duration_ns
        return duration_ns is not None and current_ns >= duration_ns


def run(
    cfg: Config,
    *,
    stop_event: threading.Event | None = None,
) -> RunResult:
    """Build one :class:`Simulation` and run it."""
    return Simulation(cfg).run(stop_event=stop_event)


__all__ = ["PaceStats", "RunResult", "Simulation", "run"]
