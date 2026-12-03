"""Non-blocking TCP client for the ``hitl-bridge`` wire stream.

Pure Python + ``perovsat_protocol``; no Basilisk or subsystem knowledge.
"""

from __future__ import annotations

import socket
import threading
import warnings
from collections import deque
from dataclasses import dataclass
from typing import Any

from perovsat_protocol import MAX_FRAME_SIZE, Frame, encode_frame

from perovsat.config import ConfigError

SOF = 0xA5
MAX_FRAME_LEN = MAX_FRAME_SIZE


def crc16_ccitt_false(data: bytes) -> int:
    """CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, no reflection, xorout 0."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def encode_envelope(frame: bytes) -> bytes:
    """Wrap ``frame`` as ``SOF | length u8 | frame | crc16 little-endian``."""
    length = len(frame)
    if length == 0 or length > MAX_FRAME_LEN:
        raise ValueError(f"frame length must be 1..{MAX_FRAME_LEN}, got {length}")
    payload = bytes(frame)
    return bytes((SOF, length)) + payload + crc16_ccitt_false(payload).to_bytes(2, "little")


@dataclass(frozen=True)
class BridgeStats:
    """Publish counters collected for one HITL bridge session."""

    address: str
    frames_enqueued: int
    frames_sent: int
    coalesced: int
    write_errors: int
    last_error: str | None


class BridgeClient:
    """Send ``perovsat_protocol.Frame`` objects over TCP without blocking callers."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 4242,
        connect_timeout_s: float = 3.0,
        write_timeout_s: float = 0.5,
        queue_size: int = 1,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.connect_timeout_s = float(connect_timeout_s)
        self.write_timeout_s = float(write_timeout_s)
        if queue_size < 1:
            raise ConfigError(f"bridge.queue_size: must be >= 1, got {queue_size!r}")
        self.queue_size = int(queue_size)

        self._queue: deque[Frame] = deque()
        self._condition = threading.Condition()
        self._stop = False
        self._closed = False
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._frames_enqueued = 0
        self._frames_sent = 0
        self._coalesced = 0
        self._write_errors = 0
        self._last_error: str | None = None

    @property
    def stats(self) -> BridgeStats:
        """Return the latest publish counters."""
        return self._snapshot()

    def send(self, frame: Frame) -> None:
        """Enqueue one ``Frame`` without blocking on socket I/O."""
        with self._condition:
            if self._closed:
                return
            if len(self._queue) >= self.queue_size:
                self._queue.popleft()
                self._coalesced += 1
            self._queue.append(frame)
            self._frames_enqueued += 1
            self._condition.notify()

    def __enter__(self) -> BridgeClient:
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def start(self, *, stop_event: threading.Event | None = None) -> None:
        """Connect to the bridge and start the daemon sender thread."""
        with self._condition:
            if self._closed:
                raise RuntimeError("BridgeClient is closed")
            if self._thread is not None:
                raise RuntimeError("BridgeClient is already started")
        if stop_event is not None and stop_event.is_set():
            return
        address = f"{self.host}:{self.port}"
        try:
            sock = socket.create_connection(
                (self.host, self.port),
                timeout=self.connect_timeout_s,
            )
        except OSError as exc:
            raise RuntimeError(f"Could not connect to HITL bridge at {address}: {exc}") from exc
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(self.write_timeout_s)
        with self._condition:
            if self._closed:
                sock.close()
                raise RuntimeError("BridgeClient is closed")
            self._stop = False
            self._sock = sock
            self._thread = threading.Thread(
                target=self._sender, name="bridge-sender", daemon=True
            )
            self._thread.start()

    def close(self) -> BridgeStats:
        """Stop the sender, close the socket, and return publish counters."""
        with self._condition:
            self._closed = True
            self._stop = True
            thread = self._thread
            self._condition.notify_all()
        if thread is not None:
            thread.join(timeout=max(1.0, self.write_timeout_s + 0.5))
        self._close_socket()
        with self._condition:
            self._thread = None
        return self._snapshot()

    def _sender(self) -> None:
        while True:
            with self._condition:
                while not self._queue and not self._stop:
                    self._condition.wait()
                if not self._queue:
                    return
                frame = self._queue.popleft()
            self._transmit(frame)

    def _transmit(self, frame: Frame) -> None:
        try:
            payload = encode_envelope(encode_frame(frame))
            with self._condition:
                sock = self._sock
            if sock is None:
                raise OSError("bridge socket is closed")
            sock.sendall(payload)
        except Exception as exc:
            with self._condition:
                self._write_errors += 1
                self._last_error = f"{type(exc).__name__}: {exc}"
                first_error = self._write_errors == 1
            if first_error:
                warnings.warn(
                    f"HITL bridge write failed for {self.host}:{self.port}: "
                    f"{type(exc).__name__}: {exc}",
                    RuntimeWarning,
                    stacklevel=2,
                )
            return
        with self._condition:
            self._frames_sent += 1

    def _close_socket(self) -> None:
        with self._condition:
            sock = self._sock
            self._sock = None
        if sock is None:
            return
        try:
            sock.close()
        except OSError:
            pass

    def _snapshot(self) -> BridgeStats:
        with self._condition:
            return BridgeStats(
                address=f"{self.host}:{self.port}",
                frames_enqueued=self._frames_enqueued,
                frames_sent=self._frames_sent,
                coalesced=self._coalesced,
                write_errors=self._write_errors,
                last_error=self._last_error,
            )


__all__ = [
    "MAX_FRAME_LEN",
    "SOF",
    "BridgeClient",
    "BridgeStats",
    "crc16_ccitt_false",
    "encode_envelope",
]
