# PEROVSAT simulation

Basilisk model of the PEROVSAT vehicle: orbit, passive magnetic attitude
control, solar generation, and battery energy. `perovsat/sim.py` wires the
physics models and drives decoupled `Output` plugins (`run(cfg, outputs=[...])`).
C++ plugins implement the permanent magnet and hysteresis rods.

## Layout

| Path | Role |
| --- | --- |
| [perovsat/defaults.py](perovsat/defaults.py) | PEROVSAT physical, orbit, and mission defaults. Zero `perovsat` imports. |
| [perovsat/config.py](perovsat/config.py) | Frozen physics and time config. No Basilisk imports. |
| [perovsat/signals.py](perovsat/signals.py) | `Output` plugin interface, `Stage` priorities, and `Signals` bus. |
| [perovsat/sim.py](perovsat/sim.py) | Builds physics models and drives `Output` plugins. |
| [perovsat/models/](perovsat/models) | Basilisk model factories. |
| [perovsat/observations/](perovsat/observations) | Face illumination and IMU sample math. No Basilisk. |
| [perovsat/recording.py](perovsat/recording.py) | Composable per-subsystem telemetry recorders and `data.py` containers. |
| [perovsat/vizard.py](perovsat/vizard.py) | Unity Vizard attachment and TCP readiness helper. |
| [perovsat/status.py](perovsat/status.py) | Live spacecraft status snapshot writer. |
| [perovsat/hitl/](perovsat/hitl) | Non-blocking HITL bridge TCP client (`BridgeClient`) and `ImuStimulusModel`. |
| [watcher.py](watcher.py) | Live telemetry watcher. |
| [runners/](runners) | Simulation and flatsat runners, plus shared plots. |
| [ExternalModules/](ExternalModules) | Permanent-magnet and hysteresis-rod plugins. |

Rod equations are in [ExternalModules/hysteresisRods/README.md](ExternalModules/hysteresisRods/README.md).
Vehicle defaults live in `perovsat/defaults.py`.

## Run

From the repository root, with Docker running:

```bash
make smoke
make test
make run SCRIPT=runners/power/run.py
```

`make run SCRIPT=...` executes any runner script.
