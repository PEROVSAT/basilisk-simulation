"""Per-tick IMU stimulus from spacecraft truth, as a perovsat-protocol sample.

The C++ ``imuStimulus`` plugin fills a ``psp_sample`` with its IMU stimulus arm
each tick. This module logs that sample in rpm and, when a HITL bridge address
is configured, sends it to the bridge as a Sample frame and logs what the
emulated device reports back.
"""

from __future__ import annotations

import math
import struct
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from Basilisk.architecture import sysModel

from perovsat.bridge import BridgeLink

# Samples stay in rad/s (protocol units); the log file and console use rpm.
RAD_S_PER_RPM = 2 * math.pi / 60

_ADDRESS_ALL = 0
_BRIDGE_ADDRESS = 254
_FRAME_LOG = 3
_LOG_RESULT = 3
_LOG_STATUS = 4
_COMMAND_GET_STATUS = 2
_RESULT_APPLIED = 1
_STATUS_FLAG_SAMPLE_PRESENT = 1
_NO_SAMPLE = 0xFFFFFFFF
_STATUS_TIMEOUT_S = 2.0


@dataclass(frozen=True)
class DeviceStatus:
    """A device's Log/Status reply: the counters used to confirm receipt."""

    text: str
    sample_present: bool
    active_sample: int
    transactions: int
    rejected_samples: int
    rx_errors: int

    @classmethod
    def from_frame(cls, frame: bytes, text: str) -> "DeviceStatus | None":
        # 20-byte prefix, log kind, then flags u16 and five u32 counters.
        if len(frame) != 43:
            return None
        flags, active, transactions, _dropped, rejected, rx_errors = struct.unpack_from(
            "<HIIIII", frame, 21)
        return cls(text, bool(flags & _STATUS_FLAG_SAMPLE_PRESENT), active,
                   transactions, rejected, rx_errors)


def add_imu_stimulus(scSim, task_name, sc_state_msg, cfg, output_dir):
    """Add the protocol sample filler and its emitter after the spacecraft."""
    from perovsat_plugins.imuStimulus import ImuStimulus

    stimulus = ImuStimulus()
    stimulus.ModelTag = "imuStimulus"
    stimulus.scStateInMsg.subscribeTo(sc_state_msg)
    emitter = ImuStimulusEmitter(cfg, output_dir, stimulus)
    # After physics and recorders (priority 0); the filler runs before the
    # emitter, and both before the realtime pacer (-100).
    scSim.AddModelToTask(task_name, stimulus, -40)
    scSim.AddModelToTask(task_name, emitter, -50)
    return emitter


class ImuStimulusEmitter(sysModel.SysModel):
    """Log the filled sample each tick and optionally send it to the bridge.

    Holds the C++ ``ImuStimulus`` filler so SWIG does not free it while the
    simulation still points to it.
    """

    def __init__(self, cfg, output_dir: Path, stimulus):
        super().__init__()
        self.ModelTag = "imuStimulusEmitter"
        self.stimulus = stimulus
        self.print_every = cfg.imu_print_every
        self.bridge_address = cfg.imu_bridge
        self.destination = cfg.imu_destination
        self.source = cfg.imu_source
        self.path = Path(output_dir) / "imu_stimulus.log"
        self.bridge_log_path = Path(output_dir) / "bridge.log"
        self.emitted = 0
        self.frames_sent = 0
        self.link: BridgeLink | None = None
        self.status_before: DeviceStatus | None = None
        self.status_after: DeviceStatus | None = None
        self.confirmation: str | None = None
        self._file = None
        self._bridge_file = None
        self._lock = threading.Lock()
        # GetStatus bookkeeping, shared with the bridge reader thread.
        self._reply_lock = threading.Lock()
        self._reply_done = threading.Event()
        self._pending_request: int | None = None
        self._pending_status: DeviceStatus | None = None
        self._pending_result = False
        self._reply: DeviceStatus | None = None
        self._request_id = 0
        # Connect while the simulation is being built, so a missing bridge
        # fails here with one clear error instead of inside Basilisk's Reset.
        if self.bridge_address:
            self.link = BridgeLink(self.bridge_address, self._on_frame)

    def Reset(self, current_time):
        if not self.stimulus.scStateInMsg.isLinked():
            raise RuntimeError("imuStimulus.scStateInMsg is not linked to a spacecraft state")
        self._close_files()
        self._file = self.path.open("w")
        self._file.write("# time_s sequence gyro_x gyro_y gyro_z  (rpm, body frame)\n")
        if self.bridge_address:
            self._bridge_file = self.bridge_log_path.open("w")
            if self.link is None:
                self.link = BridgeLink(self.bridge_address, self._on_frame)
            self._log(f"[bridge] connected to {self.bridge_address}; source {self.source}, "
                      f"sending IMU samples to device {self.destination}")
            self.status_before = self.request_status()

    def UpdateState(self, current_time):
        stimulus = self.stimulus
        if not stimulus.hasSample():
            raise RuntimeError("imuStimulus has not filled a sample; it must run before the emitter")
        sequence = stimulus.getSequence()
        wx, wy, wz = (stimulus.getGyro(axis) / RAD_S_PER_RPM for axis in range(3))
        # Six decimals: the sample is float32 (~7 significant digits).
        line = f"{current_time * 1e-9:.9f} {sequence} {wx:.6f} {wy:.6f} {wz:.6f}"
        self._file.write(line + "\n")
        self.emitted += 1
        if self.print_every and sequence % self.print_every == 0:
            print(f"[imu] {line}")
        if self.link is not None:
            frame = stimulus.sampleFrame(self.destination, self.source, time.time_ns())
            if not frame:
                raise RuntimeError(f"perovsat-protocol rejected IMU sample {sequence}")
            self.link.send(frame)
            self.frames_sent += 1

    def request_status(self) -> DeviceStatus | None:
        """Send GetStatus to the device and wait briefly for its reply.

        The device answers with a status log and then a result log carrying
        this request's ID. The reply counts only once that result arrives, so
        a late answer to an earlier request is never taken for this one.
        """
        from perovsat_plugins.imuStimulus import pspGetStatusFrame

        with self._reply_lock:
            self._request_id += 1
            request_id = self._request_id
            self._pending_request = request_id
            self._pending_status = None
            self._pending_result = False
            self._reply = None
            self._reply_done.clear()
        self.link.send(pspGetStatusFrame(self.destination, self.source, time.time_ns(),
                                         request_id))
        answered = self._reply_done.wait(_STATUS_TIMEOUT_S)
        with self._reply_lock:
            self._pending_request = None
            reply = self._reply
        if not answered:
            self._log(f"[bridge] no status reply to request {request_id} from device "
                      f"{self.destination} within {_STATUS_TIMEOUT_S:g} s")
        return reply

    def finish(self):
        """After a successful run, ask the device again and log the verdict."""
        if self.link is not None:
            self.status_after = self.request_status()
            self.confirmation = self._confirm()
            self._log(f"[confirm] {self.confirmation}")

    def _confirm(self) -> str:
        """Compare the device's counters before and after the sample stream."""
        device = f"MPU6050 emulator (device {self.destination})"
        before, after = self.status_before, self.status_after
        if before is None or after is None:
            missing = "before" if before is None else "after"
            return (f"NOT CONFIRMED: {device} did not answer GetStatus {missing} the run; "
                    f"check the bridge's devices entry and the board's UART")
        rejected = after.rejected_samples - before.rejected_samples
        rx_errors = after.rx_errors - before.rx_errors
        if rejected or rx_errors:
            return (f"FAILED: {device} rejected {rejected} of {self.frames_sent} Basilisk "
                    f"IMU samples and had {rx_errors} receive errors during the run")
        verdict = (f"CONFIRMED: {device} received {self.frames_sent} Basilisk IMU samples "
                   f"with 0 rejected and 0 receive errors")
        serving = (after.sample_present and after.active_sample != _NO_SAMPLE
                   and (not before.sample_present
                        or after.active_sample != before.active_sample))
        if serving:
            return verdict + f"; it is serving Basilisk sample {after.active_sample} on I2C"
        return (verdict + "; no I2C read yet, so no sample is active "
                "(wire the OBC to see the sample it serves)")

    def _from_device(self, frame: bytes) -> bool:
        """True for frames sent by the device(s) this emitter addresses."""
        source, destination = frame[2], frame[1]
        if source in (_BRIDGE_ADDRESS, self.source):
            return False
        if self.destination != _ADDRESS_ALL:
            return source == self.destination
        # General call: any device may answer, to us or to everyone.
        return destination in (_ADDRESS_ALL, self.source)

    def _on_frame(self, frame: bytes):
        """Bridge reader thread: log every frame the device sends."""
        from perovsat_plugins.imuStimulus import pspDescribeFrame

        if len(frame) < 21 or not self._from_device(frame):
            return  # Bridge probes and other participants' traffic.
        text = pspDescribeFrame(frame)
        self._log(f"[device] {text}")
        if frame[19] != _FRAME_LOG or frame[1] != self.source:
            return
        with self._reply_lock:
            if self._pending_request is None:
                return
            if frame[20] == _LOG_STATUS:
                self._pending_status = DeviceStatus.from_frame(frame, text)
            elif frame[20] == _LOG_RESULT and len(frame) >= 27:
                request_id = int.from_bytes(frame[21:25], "little")
                if request_id != self._pending_request or frame[25] != _COMMAND_GET_STATUS:
                    return
                if frame[26] != _RESULT_APPLIED:
                    self._log(f"[bridge] device refused status request {request_id} "
                              f"(result {frame[26]})")
                    self._reply_done.set()
                    return
                self._pending_result = True
            if self._pending_result and self._pending_status is not None:
                self._reply = self._pending_status
                self._reply_done.set()

    def _log(self, message: str):
        with self._lock:
            print(message, flush=True)
            if self._bridge_file is not None:
                self._bridge_file.write(message + "\n")
                self._bridge_file.flush()

    def close(self):
        if self.link is not None:
            self.link.close()
            self.link = None
        self._close_files()

    def _close_files(self):
        with self._lock:
            for name in ("_file", "_bridge_file"):
                handle = getattr(self, name)
                if handle is not None:
                    handle.close()
                    setattr(self, name, None)

    def summary(self):
        lines = [
            f"IMU stimulus samples: {self.emitted}",
            f"IMU stimulus log: {self.path}",
        ]
        if self.bridge_address:
            lines += [
                f"HITL bridge: {self.bridge_address} (source {self.source} -> device {self.destination})",
                f"IMU sample frames sent: {self.frames_sent}",
                f"Device status before: {self.status_before.text if self.status_before else 'no reply'}",
                f"Device status after: {self.status_after.text if self.status_after else 'no reply'}",
                f"MPU6050 confirmation: {self.confirmation or 'not checked (run did not finish)'}",
                f"Bridge log: {self.bridge_log_path}",
            ]
        return lines
