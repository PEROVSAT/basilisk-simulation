"""Unit tests for vizard helpers and StatusSnapshot."""

from __future__ import annotations

import importlib.util
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_HAS_BASILISK = importlib.util.find_spec("Basilisk") is not None

from perovsat.config import ConfigError
from perovsat.observations.faces import AU_M, FACE_NORMALS
from perovsat.signals import Signals

if _HAS_BASILISK:
    from perovsat.status import StatusSnapshot
    from perovsat.vizard import attach_vizard, wait_for_vizard


class DirectMessage:
    """Test double that puts isWritten() directly on the message (no addSubscriber)."""

    def __init__(self, payload: object, *, written: bool = True) -> None:
        self._payload = payload
        self._written = written

    def isWritten(self) -> bool:
        return self._written

    def read(self) -> object:
        return self._payload


class SubscribedReader:
    def __init__(self, written: bool = True) -> None:
        self.written = written

    def isWritten(self) -> bool:
        return self.written


class SubscribedMessage:
    """Test double mimicking Basilisk C++ Msg (isWritten() on subscriber only)."""

    def __init__(self, payload: object, reader: SubscribedReader) -> None:
        self._payload = payload
        self._reader = reader

    def addSubscriber(self) -> SubscribedReader:
        return self._reader

    def read(self) -> object:
        return self._payload


def _signals(**extra: object) -> Signals:
    values: dict[str, object] = {
        "sc_state": DirectMessage(
            SimpleNamespace(
                r_BN_N=np.zeros(3),
                sigma_BN=np.zeros(3),
            )
        ),
        "sun_state": DirectMessage(
            SimpleNamespace(
                PositionVector=np.array([AU_M, 0.0, 0.0]),
            )
        ),
        "earth_state": object(),
        "epoch_msg": object(),
    }
    values.update(extra)
    return Signals(**values)  # type: ignore[arg-type]


@unittest.skipUnless(_HAS_BASILISK, "Basilisk is not installed")
class WaitForVizardTests(unittest.TestCase):
    def test_succeeds_when_connection_accepted(self):
        class DummyConn:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch("perovsat.vizard.socket.create_connection", return_value=DummyConn()) as mock_conn:
            self.assertTrue(wait_for_vizard("127.0.0.1", 1.0))
        mock_conn.assert_called_once()
        self.assertEqual(mock_conn.call_args.args[0], ("127.0.0.1", 5556))

    def test_raises_connection_error_on_gaierror(self):
        with patch(
            "perovsat.vizard.socket.create_connection",
            side_effect=socket.gaierror("name resolution failed"),
        ):
            with self.assertRaises(ConnectionError):
                wait_for_vizard("nonexistent.invalid", 1.0)

    def test_raises_timeout_error_when_unreachable(self):
        with patch(
            "perovsat.vizard.socket.create_connection",
            side_effect=ConnectionRefusedError("refused"),
        ):
            with self.assertRaises(TimeoutError):
                wait_for_vizard("127.0.0.1", 0.05)

    def test_returns_false_immediately_when_stop_event_preset(self):
        stop = threading.Event()
        stop.set()
        with patch("perovsat.vizard.socket.create_connection") as mock_conn:
            self.assertFalse(wait_for_vizard("127.0.0.1", 10.0, stop_event=stop))
        mock_conn.assert_not_called()

    def test_returns_false_promptly_when_stop_event_set_during_wait(self):
        stop = threading.Event()

        def set_soon() -> None:
            threading.Timer(0.02, stop.set).start()

        set_soon()
        with patch(
            "perovsat.vizard.socket.create_connection",
            side_effect=ConnectionRefusedError("refused"),
        ):
            self.assertFalse(wait_for_vizard("127.0.0.1", 10.0, stop_event=stop))


@unittest.skipUnless(_HAS_BASILISK, "Basilisk is not installed")
class AttachVizardTests(unittest.TestCase):
    def test_requires_save_dir_or_live_address(self):
        with self.assertRaises(ConfigError):
            attach_vizard(SimpleNamespace())


@unittest.skipUnless(_HAS_BASILISK, "Basilisk is not installed")
class StatusSnapshotTests(unittest.TestCase):
    def test_minimal_signals_writes_sim_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "nested" / "status.txt"
            snap = StatusSnapshot(_signals(), path=out_path, interval_s=0.0)
            snap.Reset(0)
            snap.UpdateState(123_500_000_000)

            self.assertTrue(out_path.exists())
            text = out_path.read_text(encoding="utf-8")
            self.assertIn("t = 123.5 s (00:02:03)", text)
            self.assertNotIn("Sun:", text)
            self.assertNotIn("Battery:", text)
            self.assertNotIn("Faces:", text)

    def test_eclipse_and_six_faces(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "status.txt"
            eclipse_payload = SimpleNamespace(shadowFactor=1.0)
            snap = StatusSnapshot(
                _signals(eclipse=DirectMessage(eclipse_payload)),
                path=out_path,
                interval_s=0.0,
            )
            snap.Reset(0)
            snap.UpdateState(1_000_000_000)
            text = out_path.read_text(encoding="utf-8")
            self.assertIn("100.0% (Sunlight)", text)
            for face in FACE_NORMALS:
                self.assertIn(face, text)
            self.assertIn("1372.5 W/m^2", text)

            eclipse_payload.shadowFactor = 0.0
            snap.UpdateState(2_000_000_000)
            text = out_path.read_text(encoding="utf-8")
            self.assertIn("0.0% (Eclipse)", text)

    def test_power_and_battery_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "status.txt"
            bat = SimpleNamespace(storageCapacity=36000.0, storageLevel=18000.0, currentNetPower=5.0)
            panel_x = SimpleNamespace(netPower=7.5)
            sink_obc = SimpleNamespace(netPower=-2.5)
            snap = StatusSnapshot(
                _signals(
                    battery=DirectMessage(bat),
                    panels={"+X": DirectMessage(panel_x)},
                    sinks={"OBC": DirectMessage(sink_obc)},
                ),
                path=out_path,
                interval_s=0.0,
            )
            snap.Reset(0)
            snap.UpdateState(1_000_000_000)
            text = out_path.read_text(encoding="utf-8")
            self.assertIn("50.0% (5.00 / 10.00 Wh) [Charging]", text)
            self.assertIn("gen   7.50 W | load   2.50 W | net  +5.00 W (surplus)", text)

    def test_throttling_and_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "status.txt"
            reader = SubscribedReader(written=True)
            snap = StatusSnapshot(
                _signals(eclipse=SubscribedMessage(SimpleNamespace(shadowFactor=0.5), reader)),
                path=out_path,
                interval_s=1.0,
            )
            with patch("perovsat.status.time.monotonic", side_effect=[10.0, 10.2, 11.1, 11.2]):
                snap.Reset(0)
                snap.UpdateState(1_000_000_000)
                self.assertIn("t = 1.0 s", out_path.read_text(encoding="utf-8"))

                # Throttled at t=10.2
                snap.UpdateState(2_000_000_000)
                self.assertIn("t = 1.0 s", out_path.read_text(encoding="utf-8"))

                # Allowed at t=11.1
                snap.UpdateState(3_000_000_000)
                self.assertIn("t = 3.0 s", out_path.read_text(encoding="utf-8"))

                # Reset clears throttle so next tick writes immediately
                snap.Reset(0)
                snap.UpdateState(4_000_000_000)
                self.assertIn("t = 4.0 s", out_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
