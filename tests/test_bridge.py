"""Tests for the FlatSat HITL bridge client and IMU stimulus model."""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import time
import unittest
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_HAS_BASILISK = importlib.util.find_spec("Basilisk") is not None
_HAS_PROTOCOL = importlib.util.find_spec("perovsat_protocol") is not None

from perovsat.config import ConfigError

if _HAS_PROTOCOL:
    from perovsat_protocol import Frame, GetStatus, ImuStimulus, decode_frame, encode_frame

    from perovsat.hitl.bridge import (
        MAX_FRAME_LEN,
        SOF,
        BridgeClient,
        BridgeStats,
        crc16_ccitt_false,
        encode_envelope,
    )

if _HAS_BASILISK and _HAS_PROTOCOL:
    from perovsat.hitl.imu import SEQUENCE_INVALID, ImuStimulusModel, next_sequence

_UNSYNCED_LIMIT = 4096
_UNSYNCED_KEEP = 256
_EPOCH_NS = 1_700_000_000_000_000_000


class Deframer:
    """Pull complete frame payloads out of a byte stream."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def push(self, data: bytes) -> list[bytes]:
        if data:
            self._buffer.extend(data)
        frames: list[bytes] = []
        buffer = self._buffer
        while True:
            start = buffer.find(SOF)
            if start < 0:
                if len(buffer) > _UNSYNCED_LIMIT:
                    del buffer[: len(buffer) - _UNSYNCED_KEEP]
                    continue
                break
            if start:
                del buffer[:start]
            if len(buffer) < 2:
                break
            length = buffer[1]
            if length == 0 or length > MAX_FRAME_LEN:
                del buffer[:1]
                continue
            total = 4 + length
            if len(buffer) < total:
                break
            frame = bytes(buffer[2 : 2 + length])
            received = int.from_bytes(buffer[2 + length : total], "little")
            if received != crc16_ccitt_false(frame):
                del buffer[:1]
                continue
            frames.append(frame)
            del buffer[:total]
        return frames


class _Server(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(2.0)
        self.port = self.listener.getsockname()[1]
        self.received = bytearray()
        self.error = None

    def run(self):
        conn = None
        try:
            conn, _ = self.listener.accept()
            conn.settimeout(2.0)
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                self.received.extend(chunk)
        except BaseException as exc:
            self.error = exc
        finally:
            if conn is not None:
                conn.close()
            self.listener.close()


class _FailingSocket:
    def setsockopt(self, *args, **kwargs) -> None:
        pass

    def settimeout(self, timeout: float | None) -> None:
        pass

    def sendall(self, data: bytes) -> None:
        raise BrokenPipeError("broken pipe")

    def close(self) -> None:
        pass


def _imu_frame(sequence: int) -> Frame:
    return Frame(
        destination=1,
        source=252,
        time_sent=_EPOCH_NS + 1_000 + sequence,
        body=ImuStimulus(
            sequence=sequence,
            accel_m_s2=(0.1 * sequence, -0.2, 0.3),
            gyro_rad_s=(0.01 * sequence, 0.02, -0.03),
        ),
    )


@unittest.skipUnless(_HAS_PROTOCOL, "perovsat_protocol is not installed")
class FramingTests(unittest.TestCase):
    def test_crc16_ccitt_false_check_value(self):
        self.assertEqual(crc16_ccitt_false(b"123456789"), 0x29B1)
        self.assertEqual(crc16_ccitt_false(b""), 0xFFFF)

    def test_envelope_round_trip_uses_the_check_value(self):
        payload = b"123456789"
        envelope = encode_envelope(payload)
        self.assertEqual(envelope[0], SOF)
        self.assertEqual(envelope[0], 0xA5)
        self.assertEqual(envelope[1], len(payload))
        self.assertEqual(envelope[2:-2], payload)
        self.assertEqual(envelope[-2:], b"\xb1\x29")
        self.assertEqual(Deframer().push(envelope), [payload])
        self.assertEqual(encode_envelope(b"x" * 87)[1], 87)
        with self.assertRaises(ValueError):
            encode_envelope(b"")
        with self.assertRaises(ValueError):
            encode_envelope(b"x" * 88)

    def test_deframer_handles_garbage_bad_crc_and_split_chunks(self):
        good = encode_envelope(b"good")
        bad = bytearray(encode_envelope(b"bad!"))
        bad[-2:] = b"\x00\x00"
        self.assertNotEqual(crc16_ccitt_false(b"bad!"), 0)
        tail = encode_envelope(b"tail")
        stream = b"\x00\x11junk" + good + bytes(bad) + tail

        deframer = Deframer()
        frames = []
        for index in range(0, len(stream), 3):
            frames.extend(deframer.push(stream[index : index + 3]))
        frames.extend(deframer.push(b""))
        self.assertEqual(frames, [b"good", b"tail"])

        # A length of zero drops that SOF and the following real frame is kept.
        self.assertEqual(Deframer().push(bytes((0xA5, 0)) + good), [b"good"])


@unittest.skipUnless(_HAS_PROTOCOL, "perovsat_protocol is not installed")
class BridgeClientTests(unittest.TestCase):
    def _client(self, server: _Server, *, queue_size: int = 1) -> BridgeClient:
        return BridgeClient(
            host="127.0.0.1",
            port=server.port,
            queue_size=queue_size,
            connect_timeout_s=1.0,
            write_timeout_s=0.5,
        )

    def _finish(self, server: _Server, bridge: BridgeClient) -> BridgeStats:
        stats = bridge.close()
        server.join(timeout=2.0)
        self.assertFalse(server.is_alive())
        self.assertIsNone(server.error)
        return stats

    def test_queue_size_one_keeps_the_newest_frame(self):
        server = _Server()
        server.start()
        bridge = self._client(server, queue_size=1)
        try:
            frames = [_imu_frame(sequence) for sequence in range(5)]
            started = time.perf_counter()
            for frame in frames:
                bridge.send(frame)
            self.assertLess(time.perf_counter() - started, 0.02)
            bridge.start()
            stats = self._finish(server, bridge)
        finally:
            bridge.close()
            server.join(timeout=1.0)

        self.assertIsInstance(stats, BridgeStats)
        self.assertEqual(stats.frames_enqueued, 5)
        self.assertEqual(stats.coalesced, 4)
        self.assertEqual(stats.frames_sent, 1)
        self.assertEqual(stats.write_errors, 0)
        self.assertIsNone(stats.last_error)
        self.assertEqual(stats.address, f"127.0.0.1:{server.port}")
        self.assertEqual(bridge.stats, stats)

        expected_raw = encode_frame(frames[-1])
        self.assertEqual(bytes(server.received), encode_envelope(expected_raw))
        unwrapped = Deframer().push(bytes(server.received))
        self.assertEqual(unwrapped, [expected_raw])
        decoded = decode_frame(unwrapped[0])
        self.assertIsInstance(decoded.body, ImuStimulus)
        self.assertEqual(decoded.body.sequence, 4)

    def test_send_supports_non_imu_frames_such_as_get_status(self):
        server = _Server()
        server.start()
        try:
            with self._client(server, queue_size=4) as bridge:
                bridge.send(
                    Frame(
                        destination=1,
                        source=252,
                        time_sent=_EPOCH_NS,
                        body=GetStatus(request_id=42),
                    )
                )
        finally:
            server.join(timeout=2.0)
        self.assertFalse(server.is_alive())
        self.assertIsNone(server.error)
        unwrapped = Deframer().push(bytes(server.received))
        self.assertEqual(len(unwrapped), 1)
        decoded = decode_frame(unwrapped[0])
        self.assertEqual(decoded.body, GetStatus(request_id=42))

    def test_send_does_not_block_on_the_socket(self):
        server = _Server()
        server.start()
        bridge = self._client(server, queue_size=1)
        try:
            bridge.start()
            count = 40
            started = time.perf_counter()
            for sequence in range(count):
                bridge.send(_imu_frame(sequence))
            self.assertLess(time.perf_counter() - started, 0.05)
            stats = self._finish(server, bridge)
        finally:
            bridge.close()
            server.join(timeout=1.0)

        self.assertEqual(stats.frames_enqueued, count)
        self.assertEqual(stats.frames_sent + stats.coalesced, count)
        self.assertGreaterEqual(stats.frames_sent, 1)
        self.assertEqual(stats.write_errors, 0)
        self.assertIsNone(stats.last_error)
        raw_frames = Deframer().push(bytes(server.received))
        self.assertEqual(len(raw_frames), stats.frames_sent)
        decoded = [decode_frame(raw) for raw in raw_frames]
        sequences = [frame.body.sequence for frame in decoded]
        self.assertEqual(sequences, sorted(sequences))
        self.assertEqual(sequences[-1], count - 1)
        self.assertEqual(decoded[-1].time_sent, _EPOCH_NS + 1_000 + count - 1)

    def test_constructor_validation_rejects_invalid_queue_size(self):
        for queue_size in (0, -1):
            with self.subTest(queue_size=queue_size):
                with self.assertRaises(ConfigError):
                    BridgeClient(queue_size=queue_size)

    def test_send_after_close_is_ignored(self):
        bridge = BridgeClient()
        stats_first = bridge.close()
        self.assertEqual(stats_first.frames_enqueued, 0)

        bridge.send(_imu_frame(0))
        bridge.send(_imu_frame(1))
        self.assertEqual(bridge.stats.frames_enqueued, 0)
        self.assertEqual(bridge.stats.coalesced, 0)

    def test_close_without_start_is_safe_and_idempotent(self):
        bridge = BridgeClient(host="127.0.0.1", port=4242)
        first = bridge.close()
        second = bridge.close()
        self.assertIsInstance(first, BridgeStats)
        self.assertEqual(first, second)
        self.assertEqual(first.address, "127.0.0.1:4242")
        self.assertEqual(first.frames_enqueued, 0)
        self.assertEqual(first.frames_sent, 0)
        self.assertEqual(first.write_errors, 0)
        self.assertIsNone(first.last_error)

    def test_start_with_stop_event_set_returns_early_without_connecting(self):
        stop_event = threading.Event()
        stop_event.set()
        bridge = BridgeClient(host="127.0.0.1", port=1)
        with mock.patch("perovsat.hitl.bridge.socket.create_connection") as connect:
            bridge.start(stop_event=stop_event)
            connect.assert_not_called()
        stats = bridge.close()
        self.assertEqual(stats.write_errors, 0)

    def test_first_write_error_emits_one_runtime_warning(self):
        bridge = BridgeClient(host="127.0.0.1", port=4242, queue_size=10)
        with mock.patch(
            "perovsat.hitl.bridge.socket.create_connection",
            return_value=_FailingSocket(),
        ):
            bridge.start()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            for sequence in range(3):
                bridge.send(_imu_frame(sequence))
            stats = bridge.close()

        self.assertEqual(stats.frames_enqueued, 3)
        self.assertEqual(stats.frames_sent, 0)
        self.assertEqual(stats.write_errors, 3)
        self.assertEqual(stats.last_error, "BrokenPipeError: broken pipe")
        runtime_warnings = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(len(runtime_warnings), 1)
        self.assertIn("BrokenPipeError: broken pipe", str(runtime_warnings[0].message))

    def test_context_manager_starts_and_closes(self):
        server = _Server()
        server.start()
        try:
            with self._client(server) as bridge:
                bridge.send(_imu_frame(0))
        finally:
            server.join(timeout=2.0)
        self.assertFalse(server.is_alive())
        self.assertIsNone(server.error)
        self.assertEqual(bridge.stats.frames_sent, 1)


@unittest.skipUnless(_HAS_BASILISK and _HAS_PROTOCOL, "Basilisk or perovsat_protocol is not installed")
class ImuStimulusModelTests(unittest.TestCase):
    def test_next_sequence_skips_the_reserved_value(self):
        self.assertEqual(SEQUENCE_INVALID, 0xFFFFFFFF)
        self.assertEqual(next_sequence(0), 1)
        self.assertEqual(next_sequence(SEQUENCE_INVALID - 2), SEQUENCE_INVALID - 1)
        self.assertEqual(next_sequence(SEQUENCE_INVALID - 1), 0)

        seq = SEQUENCE_INVALID - 2
        seen = []
        for _ in range(4):
            seq = next_sequence(seq)
            seen.append(seq)
        self.assertEqual(seen, [SEQUENCE_INVALID - 1, 0, 1, 2])
        self.assertNotIn(SEQUENCE_INVALID, seen)

    def test_constructor_validation(self):
        bridge = BridgeClient()
        with self.assertRaises(ValueError):
            ImuStimulusModel(None, bridge)
        with self.assertRaises(ConfigError):
            ImuStimulusModel(object(), bridge, source_address=7, destination_address=7)

    def test_tick_zero_nan_guard_and_reset(self):
        payload = SimpleNamespace(
            omega_BN_B=(0.1, -0.2, 0.3),
            nonConservativeAccelpntB_B=(float("nan"), float("nan"), float("nan")),
        )
        msg = SimpleNamespace(read=lambda: payload)
        bridge = BridgeClient(queue_size=8)
        sent: list[Frame] = []
        bridge.send = sent.append  # type: ignore[method-assign]

        model = ImuStimulusModel(
            msg,
            bridge,
            source_address=252,
            destination_address=1,
            scenario_epoch_utc_ns=_EPOCH_NS,
        )
        model.Reset(0)
        model.UpdateState(0)

        payload.nonConservativeAccelpntB_B = (1.5, -2.5, 3.5)
        model.UpdateState(500_000_000)

        model.Reset(0)
        payload.nonConservativeAccelpntB_B = (float("nan"), 0.0, 0.0)
        model.UpdateState(0)

        self.assertEqual(len(sent), 3)
        self.assertEqual(sent[0].time_sent, _EPOCH_NS)
        self.assertEqual(sent[0].body, ImuStimulus(0, (0.0, 0.0, 0.0), (0.1, -0.2, 0.3)))
        self.assertEqual(sent[1].time_sent, _EPOCH_NS + 500_000_000)
        self.assertEqual(sent[1].body, ImuStimulus(1, (1.5, -2.5, 3.5), (0.1, -0.2, 0.3)))
        self.assertEqual(sent[2].body, ImuStimulus(0, (0.0, 0.0, 0.0), (0.1, -0.2, 0.3)))


if __name__ == "__main__":
    unittest.main()
