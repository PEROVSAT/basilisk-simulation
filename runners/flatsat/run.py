"""Live FlatSat session at 1× until SIGINT or SIGTERM.

``--utc`` is the scenario epoch. ``--imu HZ`` publishes IMU stimulus and steps
the vehicle at that period (one task, so stimulus cannot run faster than the
dynamics). ``--rotation YAW,PITCH,ROLL`` is the launch attitude in degrees: a
3-2-1 sequence of the body frame relative to inertial (yaw about Z, then pitch
about Y, then roll about X). +90 deg pitch matches the MRP
``(0, tan(π/8), 0)``: inertial +X lies on body +Z. Body rate stays at the
default tip-off.

The bridge must already be listening. With Docker, the controller reaches it
via ``DOCKER_ARGS='--network host'``.
"""

from __future__ import annotations

import argparse
import math
import re
import signal
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from perovsat import defaults
from perovsat.config import Config, InitialStateConfig, PaceConfig, TimeConfig

_MONTHS = (
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
)
_SPICE_UTC = re.compile(
    r"^(\d{4}) ([A-Za-z]{3}) (\d{1,2}) "
    r"(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?) \(UTC\)$"
)
_UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Scenario:
    """Resolved FlatSat command line. Pure data; no Basilisk objects."""

    epoch_utc: str
    epoch_ns: int
    sigma_bn: tuple[float, float, float] | None
    rotation_deg: tuple[float, float, float] | None
    step_s: float
    imu_hz: float | None
    bridge: tuple[str, int]


def parse_utc(text: str) -> datetime:
    """Parse an ISO-8601 time or a Basilisk ``YYYY MON DD HH:MM:SS (UTC)`` string."""
    stripped = text.strip()
    spice = _SPICE_UTC.fullmatch(stripped)
    if spice is not None:
        return _parse_spice_utc(spice)
    iso = stripped[:-1] + "+00:00" if stripped.endswith(("Z", "z")) else stripped
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "expected ISO-8601 UTC, for example 2026-06-21T12:00:00Z"
        ) from exc
    if moment.tzinfo is None:
        raise argparse.ArgumentTypeError(
            "UTC time needs a timezone, for example 2026-06-21T12:00:00Z"
        )
    return moment.astimezone(timezone.utc)


def format_spice_utc(moment: datetime) -> str:
    """Format ``moment`` as the calendar string Basilisk's SPICE interface expects."""
    moment = moment.astimezone(timezone.utc)
    seconds = f"{moment.second + moment.microsecond / 1_000_000:09.6f}".rstrip("0")
    if seconds.endswith("."):
        seconds += "0"
    return (
        f"{moment.year} {_MONTHS[moment.month - 1]} {moment.day:02d} "
        f"{moment.hour:02d}:{moment.minute:02d}:{seconds} (UTC)"
    )


def unix_ns(moment: datetime) -> int:
    """Nanoseconds since the Unix epoch, at ``datetime`` microsecond resolution."""
    moment = moment.astimezone(timezone.utc)
    delta = moment - _UNIX_EPOCH
    return (
        delta.days * 86_400 * 1_000_000_000
        + delta.seconds * 1_000_000_000
        + delta.microseconds * 1_000
    )


def euler321_deg_to_mrp(
    yaw_deg: float, pitch_deg: float, roll_deg: float
) -> tuple[float, float, float]:
    """Short-rotation MRP for a 3-2-1 Euler attitude, in degrees.

    Same map as Basilisk ``euler3212MRP``: half-angle Euler parameters, then
    ``σ = q_v / (1 + q_s)`` with ``q_s >= 0``.
    """
    yaw, pitch, roll = (math.radians(v) / 2.0 for v in (yaw_deg, pitch_deg, roll_deg))
    c1, s1 = math.cos(yaw), math.sin(yaw)
    c2, s2 = math.cos(pitch), math.sin(pitch)
    c3, s3 = math.cos(roll), math.sin(roll)
    q0 = c1 * c2 * c3 + s1 * s2 * s3
    q1 = c1 * c2 * s3 - s1 * s2 * c3
    q2 = c1 * s2 * c3 + s1 * c2 * s3
    q3 = s1 * c2 * c3 - c1 * s2 * s3
    if q0 < 0.0:
        q0, q1, q2, q3 = -q0, -q1, -q2, -q3
    scale = 1.0 + q0
    return (q1 / scale, q2 / scale, q3 / scale)


def hz_to_step_s(hz: float) -> float:
    """Simulation step for a stimulus rate, snapped to an integer nanosecond period."""
    if not math.isfinite(hz) or hz <= 0.0:
        raise argparse.ArgumentTypeError("rate must be finite and > 0")
    period_ns = round(1_000_000_000 / hz)
    if period_ns < 1:
        raise argparse.ArgumentTypeError("rate must be slower than 1 GHz")
    return period_ns / 1_000_000_000


def parse_hz(text: str) -> float:
    """Argparse type for ``--imu HZ``."""
    try:
        hz = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a rate in Hz") from exc
    hz_to_step_s(hz)
    return hz


def parse_rotation(text: str) -> tuple[float, float, float]:
    """Argparse type for ``YAW,PITCH,ROLL`` degrees."""
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("expected YAW,PITCH,ROLL in degrees")
    try:
        yaw, pitch, roll = (float(part) for part in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected YAW,PITCH,ROLL in degrees") from exc
    if not all(math.isfinite(angle) for angle in (yaw, pitch, roll)):
        raise argparse.ArgumentTypeError("angles must be finite")
    return (yaw, pitch, roll)


def parse_bridge(text: str) -> tuple[str, int]:
    """Argparse type for ``HOST:PORT``."""
    host, sep, port_text = text.rpartition(":")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not sep or not host:
        raise argparse.ArgumentTypeError("expected HOST:PORT")
    try:
        port = int(port_text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be in 1..65535")
    return (host, port)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the FlatSat command line."""
    parser = argparse.ArgumentParser(
        description="Run the PEROVSAT FlatSat session at 1x until interrupted."
    )
    parser.add_argument(
        "--utc",
        type=parse_utc,
        default=parse_utc(defaults.EPOCH_UTC),
        help="scenario start as ISO-8601 (default: 2026-06-21T12:00:00Z)",
    )
    parser.add_argument(
        "--imu",
        type=parse_hz,
        metavar="HZ",
        help="publish IMU stimulus at HZ; the vehicle steps at that period",
    )
    parser.add_argument(
        "--rotation",
        type=parse_rotation,
        metavar="YAW,PITCH,ROLL",
        help=(
            "launch attitude in degrees, 3-2-1 Euler "
            "(yaw about Z, pitch about Y, roll about X), body relative to inertial"
        ),
    )
    parser.add_argument(
        "--bridge",
        type=parse_bridge,
        default=("127.0.0.1", 4242),
        metavar="HOST:PORT",
        help="HITL bridge address (default: 127.0.0.1:4242)",
    )
    return parser.parse_args(argv)


def build_scenario(args: argparse.Namespace) -> Scenario:
    """Turn parsed arguments into the epoch, attitude, and step the session uses."""
    epoch = args.utc
    sigma = None if args.rotation is None else euler321_deg_to_mrp(*args.rotation)
    step_s = defaults.STEP_S if args.imu is None else hz_to_step_s(args.imu)
    return Scenario(
        epoch_utc=format_spice_utc(epoch),
        epoch_ns=unix_ns(epoch),
        sigma_bn=sigma,
        rotation_deg=args.rotation,
        step_s=step_s,
        imu_hz=args.imu,
        bridge=args.bridge,
    )


def build_config(scenario: Scenario) -> Config:
    """Default vehicle with the scenario epoch, launch attitude, and 1× clock."""
    if scenario.sigma_bn is None:
        initial = InitialStateConfig(epoch_utc=scenario.epoch_utc)
    else:
        initial = InitialStateConfig(
            epoch_utc=scenario.epoch_utc,
            sigma_bn=scenario.sigma_bn,
        )
    return Config(
        name="flatsat",
        initial=initial,
        time=TimeConfig(step_s=scenario.step_s, duration_s=None, pace=PaceConfig()),
    )


def main(argv: list[str] | None = None) -> None:
    """Parse the command line, connect any requested stimulus, and run at 1×."""
    scenario = build_scenario(parse_args(argv))
    _announce(scenario)
    stop = threading.Event()

    def _stop(signum: int, _frame: object) -> None:
        stop.set()
        if signum == signal.SIGINT:
            raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    try:
        _run(scenario, stop)
    except KeyboardInterrupt:
        print("FlatSat interrupted", flush=True)


def _announce(scenario: Scenario) -> None:
    print(
        f"FlatSat  {scenario.epoch_utc}  step {scenario.step_s:.9g} s  pace 1x",
        flush=True,
    )
    if scenario.rotation_deg is None or scenario.sigma_bn is None:
        print("         launch rotation: default attitude", flush=True)
    else:
        yaw, pitch, roll = scenario.rotation_deg
        sx, sy, sz = scenario.sigma_bn
        print(
            "         launch rotation "
            f"yaw {yaw:g}, pitch {pitch:g}, roll {roll:g} deg"
            f"  MRP ({sx:.6f}, {sy:.6f}, {sz:.6f})",
            flush=True,
        )
    if scenario.imu_hz is None:
        print("         IMU off", flush=True)
        return
    host, port = scenario.bridge
    print(f"         IMU {scenario.imu_hz:g} Hz -> {host}:{port}", flush=True)


def _run(scenario: Scenario, stop: threading.Event) -> None:
    from perovsat.hitl.bridge import BridgeClient
    from perovsat.hitl.imu import ImuStimulusModel
    from perovsat.signals import Stage
    from perovsat.sim import Simulation

    cfg = build_config(scenario)
    bridge = None
    try:
        if scenario.imu_hz is not None:
            host, port = scenario.bridge
            bridge = BridgeClient(host=host, port=port)
            if not stop.is_set():
                bridge.start()
        if stop.is_set():
            print("FlatSat interrupted", flush=True)
            return
        sim = Simulation(cfg)
        if bridge is not None:
            sim.add(
                ImuStimulusModel(
                    sim.signals.sc_state,
                    bridge,
                    scenario_epoch_utc_ns=scenario.epoch_ns,
                ),
                Stage.OUTPUT,
            )
        result = sim.run(stop_event=stop)
        print(f"FlatSat {result.status} at t={result.sim_time_s:.3f} s", flush=True)
    finally:
        if bridge is not None:
            stats = bridge.close()
            print(
                f"[bridge] {stats.address} | sent {stats.frames_sent} | "
                f"coalesced {stats.coalesced} | write errors {stats.write_errors}",
                flush=True,
            )
            if stats.last_error is not None:
                print(f"[bridge] last error: {stats.last_error}", flush=True)


def _parse_spice_utc(match: re.Match[str]) -> datetime:
    year, month_name, day, hour, minute, second = match.groups()
    try:
        month = _MONTHS.index(month_name.upper()) + 1
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"unknown month {month_name!r}") from exc
    whole, dot, frac = second.partition(".")
    if len(frac) > 6:
        raise argparse.ArgumentTypeError("UTC time supports microsecond precision")
    microsecond = int(frac.ljust(6, "0")) if dot else 0
    try:
        return datetime(
            int(year),
            month,
            int(day),
            int(hour),
            int(minute),
            int(whole),
            microsecond,
            tzinfo=timezone.utc,
        )
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


if __name__ == "__main__":
    main()
