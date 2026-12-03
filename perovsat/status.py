"""Human-readable live telemetry snapshots written atomically to disk."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from Basilisk.architecture import sysModel

from perovsat.observations.faces import FACE_NORMALS, compute_face_readings
from perovsat.signals import Signals

DEFAULT_STATUS_PATH = Path(".build/status.txt")


def _subscribe(message: Any) -> Any | None:
    if message is None:
        return None
    add = getattr(message, "addSubscriber", None)
    if not callable(add):
        return None
    return add()


def _read_message(message: Any, reader: Any = None) -> Any | None:
    if message is None:
        return None
    if reader is not None:
        if not reader.isWritten():
            return None
    else:
        is_written = getattr(message, "isWritten", None)
        if callable(is_written) and not is_written():
            return None
    read = getattr(message, "read", None)
    if not callable(read):
        return None
    return read()


def _sum_power(messages: tuple[Any, ...], readers: tuple[Any, ...], *, invert: bool) -> float:
    total = 0.0
    for message, reader in zip(messages, readers, strict=True):
        payload = _read_message(message, reader)
        if payload is None:
            continue
        watts = float(payload.netPower)
        total += -watts if invert else watts
    return total


def format_status(
    current_time_ns: int,
    *,
    eclipse_payload: Any | None = None,
    has_eclipse: bool = False,
    sc_payload: Any | None = None,
    sun_payload: Any | None = None,
    battery_payload: Any | None = None,
    has_battery: bool = False,
    generation_w: float = 0.0,
    load_w: float = 0.0,
) -> str:
    """Format a compact plain-text telemetry snapshot."""
    sim_s = float(current_time_ns) * 1e-9
    total_s = max(0, int(sim_s))
    hours, rem = divmod(total_s, 3600)
    minutes, seconds = divmod(rem, 60)
    lines = [f"t = {sim_s:.1f} s ({hours:02d}:{minutes:02d}:{seconds:02d})"]

    if has_eclipse:
        if eclipse_payload is None:
            lines.append("Sun:     awaiting data")
        else:
            illumination = min(1.0, max(0.0, float(eclipse_payload.shadowFactor)))
            if illumination <= 1e-9:
                state = "Eclipse"
            elif illumination >= 1.0 - 1e-9:
                state = "Sunlight"
            else:
                state = "Partial eclipse"
            lines.append(f"Sun:     {100.0 * illumination:5.1f}% ({state})")

    if has_battery:
        if battery_payload is None:
            lines.append("Battery: awaiting data")
        else:
            capacity_j = float(battery_payload.storageCapacity)
            stored_j = float(battery_payload.storageLevel)
            net_w = float(battery_payload.currentNetPower)
            soc = min(1.0, max(0.0, stored_j / capacity_j)) if capacity_j > 0.0 else 0.0
            if soc <= 1e-9 and net_w <= 1e-6:
                bat_state = "Depleted"
            elif soc >= 1.0 - 1e-9 and net_w >= -1e-6:
                bat_state = "Full"
            elif net_w > 1e-6:
                bat_state = "Charging"
            elif net_w < -1e-6:
                bat_state = "Discharging"
            else:
                bat_state = "Idle"
            low = " | LOW" if soc <= 0.2 else ""
            direction = "surplus" if net_w > 1e-6 else ("deficit" if net_w < -1e-6 else "balanced")
            lines.append(
                f"Battery: {100.0 * soc:5.1f}% ({stored_j / 3600.0:.2f} / {capacity_j / 3600.0:.2f} Wh)"
                f" [{bat_state}{low}]"
            )
            lines.append(
                f"Power:   gen {generation_w:6.2f} W | load {load_w:6.2f} W | net {net_w:+6.2f} W ({direction})"
            )

    if has_eclipse:
        if eclipse_payload is None or sc_payload is None or sun_payload is None:
            lines.append("Faces:   awaiting data")
        else:
            illumination = min(1.0, max(0.0, float(eclipse_payload.shadowFactor)))
            readings = compute_face_readings(
                sc_payload.r_BN_N,
                sc_payload.sigma_BN,
                sun_payload.PositionVector,
                illumination,
            )
            if readings is None:
                lines.append("Faces:   unavailable")
            else:
                lines.append("Faces:")
                for face in FACE_NORMALS:
                    reading = readings[face]
                    lines.append(
                        f"  {face}  {100.0 * reading.illumination:5.1f}%  "
                        f"{reading.irradiance_w_m2:6.1f} W/m^2  ({reading.state_label})"
                    )

    return "\n".join(lines) + "\n"


class StatusSnapshot(sysModel.SysModel):
    """Basilisk model that periodically writes human-readable status snapshots."""

    def __init__(
        self,
        signals: Signals,
        path: Path | str = DEFAULT_STATUS_PATH,
        *,
        interval_s: float = 0.25,
    ) -> None:
        super().__init__()
        self.ModelTag = "statusSnapshot"
        self._signals = signals
        self._path = Path(path)
        self._interval_s = float(interval_s)
        self._last_write: float | None = None

        self._panels = tuple(signals.panels.values())
        self._sinks = tuple(signals.sinks.values())
        self._sc_reader = _subscribe(signals.sc_state)
        self._sun_reader = _subscribe(signals.sun_state)
        self._eclipse_reader = _subscribe(signals.eclipse)
        self._battery_reader = _subscribe(signals.battery)
        self._panel_readers = tuple(_subscribe(m) for m in self._panels)
        self._sink_readers = tuple(_subscribe(m) for m in self._sinks)

    def Reset(self, current_time: int) -> None:
        self._last_write = None

    def UpdateState(self, current_time: int) -> None:
        now = time.monotonic()
        if self._last_write is not None and now - self._last_write < self._interval_s:
            return
        self._last_write = now

        has_eclipse = self._signals.eclipse is not None
        has_battery = self._signals.battery is not None
        eclipse_payload = _read_message(self._signals.eclipse, self._eclipse_reader) if has_eclipse else None
        sc_payload = _read_message(self._signals.sc_state, self._sc_reader) if has_eclipse else None
        sun_payload = _read_message(self._signals.sun_state, self._sun_reader) if has_eclipse else None
        battery_payload = _read_message(self._signals.battery, self._battery_reader) if has_battery else None
        generation_w = _sum_power(self._panels, self._panel_readers, invert=False) if has_battery else 0.0
        load_w = _sum_power(self._sinks, self._sink_readers, invert=True) if has_battery else 0.0

        text = format_status(
            current_time,
            eclipse_payload=eclipse_payload,
            has_eclipse=has_eclipse,
            sc_payload=sc_payload,
            sun_payload=sun_payload,
            battery_payload=battery_payload,
            has_battery=has_battery,
            generation_w=generation_w,
            load_w=load_w,
        )
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_name(f".{self._path.name}.tmp")
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, self._path)


__all__ = ["DEFAULT_STATUS_PATH", "StatusSnapshot"]
