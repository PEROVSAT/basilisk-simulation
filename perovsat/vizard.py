"""Minimalist Vizard 3D attachment and TCP readiness helper."""

from __future__ import annotations

import inspect
import socket
import threading
import time
import warnings
from math import pi
from pathlib import Path
from typing import Any

from Basilisk.simulation import vizInterface
from Basilisk.utilities import vizSupport

from perovsat.config import ConfigError, Vec3
from perovsat.signals import Stage


def wait_for_vizard(
    address: str,
    timeout_s: float = 120.0,
    *,
    stop_event: threading.Event | None = None,
) -> bool:
    """Probe TCP readiness only; Basilisk still performs the actual handshake."""
    if stop_event is not None and stop_event.is_set():
        return False
    deadline = time.monotonic() + timeout_s
    last_error: OSError | None = None
    while (remaining := deadline - time.monotonic()) > 0:
        if stop_event is not None and stop_event.is_set():
            return False
        try:
            with socket.create_connection((address, 5556), timeout=min(0.2, remaining)):
                pass
        except socket.gaierror as exc:
            raise ConnectionError(f"Cannot resolve Vizard host {address!r}") from exc
        except OSError as exc:
            last_error = exc
            delay = min(0.05, max(0.0, deadline - time.monotonic()))
            if stop_event is not None:
                if stop_event.wait(delay):
                    return False
            else:
                time.sleep(delay)
        else:
            return True
    if stop_event is not None and stop_event.is_set():
        return False
    raise TimeoutError(
        f"Vizard listener at tcp://{address}:5556 was not reachable within "
        f"{timeout_s:g} s. Check the address, Receive & Reply mode, and network access."
    ) from last_error


def _accepts_model_priority(enable: Any) -> bool:
    try:
        return "ModelPriority" in inspect.signature(enable).parameters
    except (TypeError, ValueError):
        return False


def _enable_visualization(sim: Any, **kwargs: Any) -> Any:
    """Start the Unity viewer and pin it to ``Stage.OUTPUT``."""
    enable = vizSupport.enableUnityVisualization
    priority = int(Stage.OUTPUT)
    if _accepts_model_priority(enable):
        kwargs["ModelPriority"] = priority
        return enable(sim.bsk, sim.task, sim.spacecraft, **kwargs)

    original = sim.bsk.AddModelToTask

    def add_at_output(task_name: str, model: Any, model_priority: Any = None, *args: Any, **add_kwargs: Any) -> Any:
        return original(task_name, model, priority)

    sim.bsk.AddModelToTask = add_at_output
    try:
        return enable(sim.bsk, sim.task, sim.spacecraft, **kwargs)
    finally:
        sim.bsk.AddModelToTask = original


def attach_vizard(
    sim: Any,
    *,
    save_dir: Path | str | None = None,
    name: str = "perovsat",
    live_address: str | None = None,
    model_path: str | None = None,
    model_rotation_rad: Vec3 = (-pi / 2, -pi / 2, 0.0),
) -> Any:
    """Attach Unity Vizard playback or live streaming to ``sim``."""
    if save_dir is None and live_address is None:
        raise ConfigError("vizard: set at least one of save_dir or live_address")

    streams_live = live_address is not None
    if not vizSupport.vizFound:
        if streams_live:
            raise RuntimeError("Live Vizard requested but Vizard support is unavailable")
        warnings.warn(
            "Vizard support not found; skipping Unity visualization output.",
            RuntimeWarning,
            stacklevel=2,
        )
        return None

    save_prefix: str | None = None
    if save_dir is not None:
        save_path = Path(save_dir)
        save_path.mkdir(parents=True, exist_ok=True)
        save_prefix = str((save_path / name).resolve())

    viz = _enable_visualization(sim, saveFile=save_prefix, liveStream=streams_live)
    if viz is None:
        raise RuntimeError("enableUnityVisualization returned no viewer")

    spacecraft_name = sim.spacecraft.ModelTag
    viz.settings.spacecraftCSon = 1
    viz.settings.showCSLabels = 1
    viz.settings.forceStartAtSpacecraftLocalView = 1

    sun_line = vizInterface.PointLine()
    sun_line.fromBodyName = spacecraft_name
    sun_line.toBodyName = sim.signals.sun_display_name
    sun_line.lineColor = vizSupport.toRGBA255([255, 205, 64, 255])
    lines = viz.settings.pointLineList
    if hasattr(lines, "push_back"):
        lines.push_back(sun_line)
    else:
        lines.append(sun_line)

    vizSupport.customModelList.clear()
    if model_path is not None:
        vizSupport.createCustomModel(
            viz,
            modelPath=model_path,
            simBodiesToModify=[spacecraft_name],
            offset=[0.0, 0.0, 0.0],
            rotation=[float(model_rotation_rad[0]), float(model_rotation_rad[1]), float(model_rotation_rad[2])],
            scale=[1.0, 1.0, 1.0],
        )

    if live_address is not None:
        viz.reqComAddress = live_address

    sim.keep(viz, sun_line)
    return viz


__all__ = ["attach_vizard", "wait_for_vizard"]
