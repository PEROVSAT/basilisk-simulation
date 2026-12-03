"""Host-side tests for telemetry data and composable recording helpers. No Basilisk."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat.config import ConfigError
from perovsat.observations.faces import AU_M, SOLAR_FLUX_EARTH_W_M2
from perovsat.recording import (
    record_attitude,
    record_eclipse,
    record_faces,
    record_imu,
    record_mag,
    record_pmac,
    record_power,
    record_sun,
)
from perovsat.signals import Signals

_NS = 1_000_000_000


class Message:
    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return f"Message({self.name})"


class FakeRecorder:
    def __init__(self) -> None:
        self._times = np.zeros(0, dtype=np.int64)
        self._fields: list[str] = []

    def times(self):
        return self._times

    def load(self, times_ns, **fields) -> None:
        self._times = np.asarray(times_ns, dtype=np.int64).copy()
        self._fields = list(fields)
        for name, value in fields.items():
            setattr(self, name, np.asarray(value, dtype=np.float64))


class FakeSim:
    def __init__(self, signals: Signals, *, step_ns: int = _NS) -> None:
        self.signals = signals
        self.step_ns = step_ns
        self._by_key: dict[tuple[int, int], FakeRecorder] = {}
        self.calls: list[tuple[Message, int]] = []
        self.recorders: list[FakeRecorder] = []

    def record(self, msg: Message, period_ns: int) -> FakeRecorder:
        period = int(period_ns)
        key = (id(msg), period)
        existing = self._by_key.get(key)
        if existing is not None:
            return existing
        recorder = FakeRecorder()
        self._by_key[key] = recorder
        self.calls.append((msg, period))
        self.recorders.append(recorder)
        return recorder


def _signals(**extra) -> Signals:
    values = {
        "sc_state": Message("sc"),
        "sun_state": Message("sun"),
        "earth_state": Message("earth"),
        "epoch_msg": Message("epoch"),
    }
    values.update(extra)
    return Signals(**values)


def _load(sim: FakeSim, times, columns: dict) -> None:
    for (message, period), recorder in zip(sim.calls, sim.recorders, strict=True):
        if period != _NS:
            raise AssertionError(f"unexpected period {period}")
        recorder.load(times, **columns[message])


def _zeros(count: int) -> np.ndarray:
    return np.zeros((count, 3), dtype=np.float64)


class RecordingValidationTests(unittest.TestCase):
    def test_period_validation(self):
        sim = FakeSim(_signals(), step_ns=_NS)
        for bad_every in (0.0, float("nan"), 1.5):
            with self.subTest(every_s=bad_every):
                with self.assertRaisesRegex(ConfigError, "recording.every_s"):
                    record_attitude(sim, every_s=bad_every)
        self.assertEqual(sim.calls, [])

    def test_missing_signals_validation(self):
        with self.assertRaisesRegex(ValueError, "signals.sc_state"):
            record_attitude(FakeSim(_signals(sc_state=None)))
        with self.assertRaisesRegex(ValueError, "signals.sc_state"):
            record_imu(FakeSim(_signals(sc_state=None)))
        with self.assertRaisesRegex(ValueError, "signals.mag_field"):
            record_mag(FakeSim(_signals()))
        with self.assertRaisesRegex(ValueError, "signals.eclipse"):
            record_eclipse(FakeSim(_signals()))
        with self.assertRaisesRegex(ValueError, "signals.eclipse"):
            record_faces(FakeSim(_signals()))
        with self.assertRaisesRegex(ValueError, "signals.sun_state"):
            record_faces(FakeSim(_signals(sun_state=None, eclipse=Message("ecl"))))
        with self.assertRaisesRegex(ValueError, "signals.sun_state"):
            record_sun(FakeSim(_signals(sun_state=None)))
        with self.assertRaisesRegex(ValueError, "PMAC recording requires"):
            record_pmac(FakeSim(_signals()))
        with self.assertRaisesRegex(ValueError, "tags differ"):
            record_pmac(
                FakeSim(
                    _signals(
                        rod_torques={"X1": Message("rt")},
                        rod_hysteresis={},
                    )
                )
            )
        with self.assertRaisesRegex(ValueError, "signals.battery"):
            record_power(FakeSim(_signals()))
        with self.assertRaisesRegex(ValueError, "battery_capacity_ws"):
            record_power(
                FakeSim(_signals(battery=Message("bat"), battery_capacity_ws=0.0))
            )


class RecordingTests(unittest.TestCase):
    def test_attitude_faces_and_imu_deduplicate_spacecraft_recorder(self):
        eclipse = Message("eclipse")
        signals = _signals(eclipse=eclipse)
        sim = FakeSim(signals)

        record_attitude(sim, every_s=1.0)
        record_faces(sim, every_s=1.0)
        record_imu(sim, every_s=1.0)

        self.assertEqual(
            [message.name for message, _ in sim.calls],
            ["sc", "sun", "eclipse"],
        )
        self.assertEqual(sum(message is signals.sc_state for message, _ in sim.calls), 1)
        self.assertEqual([period for _, period in sim.calls], [_NS, _NS, _NS])

    def test_read_attitude_power_faces_and_tick_zero_imu(self):
        sc = Message("sc")
        sun = Message("sun")
        eclipse = Message("eclipse")
        battery = Message("battery")
        panel_x = Message("+X")
        panel_y = Message("+Y")
        sink_obc = Message("OBC")
        sink_imu = Message("IMU")
        signals = Signals(
            sc_state=sc,
            sun_state=sun,
            earth_state=Message("earth"),
            epoch_msg=Message("epoch"),
            eclipse=eclipse,
            battery=battery,
            battery_capacity_ws=100.0,
            panels={"+X": panel_x, "+Y": panel_y},
            sinks={"OBC": sink_obc, "IMU": sink_imu},
        )
        sim = FakeSim(signals)
        att_h = record_attitude(sim, every_s=1.0)
        pwr_h = record_power(sim, every_s=1.0)
        faces_h = record_faces(sim, every_s=1.0)
        imu_h = record_imu(sim, every_s=1.0)

        self.assertEqual(sum(message is sc for message, _ in sim.calls), 1)
        self.assertEqual(sum(message is eclipse for message, _ in sim.calls), 1)

        times = [0, _NS]
        omega = np.array([[0.1, 0.0, 0.0], [0.0, 0.2, 0.0]])
        accel = np.array([[np.nan, np.nan, np.nan], [1.5, -2.5, 3.5]])
        sun_position = _zeros(2)
        sun_position[:, 0] = AU_M
        _load(
            sim,
            times,
            {
                sc: {
                    "sigma_BN": _zeros(2),
                    "omega_BN_B": omega,
                    "r_BN_N": _zeros(2),
                    "v_BN_N": _zeros(2),
                    "nonConservativeAccelpntB_B": accel,
                },
                sun: {"PositionVector": sun_position},
                eclipse: {"shadowFactor": np.array([1.0, 0.4])},
                battery: {"storageLevel": np.array([80.0, 40.0])},
                panel_x: {"netPower": np.array([10.0, 3.0])},
                panel_y: {"netPower": np.array([2.0, 1.0])},
                sink_obc: {"netPower": np.array([-1.0, -2.0])},
                sink_imu: {"netPower": np.array([-0.5, -0.25])},
            },
        )

        attitude = att_h.read()
        power = pwr_h.read()
        faces = faces_h.read()
        imu = imu_h.read()

        np.testing.assert_allclose(attitude.omega_deg, np.degrees(omega))
        np.testing.assert_allclose(power.soc, [0.8, 0.4])
        np.testing.assert_allclose(power.generation_w, [12.0, 4.0])
        np.testing.assert_allclose(power.consumption_w, [1.5, 2.25])
        np.testing.assert_allclose(power.net_w, [10.5, 1.75])
        np.testing.assert_allclose(power.panels["+X"], [10.0, 3.0])
        np.testing.assert_allclose(power.sinks["OBC"], [1.0, 2.0])
        np.testing.assert_array_equal(power.eclipsed, [False, True])

        flux = SOLAR_FLUX_EARTH_W_M2
        np.testing.assert_allclose(faces.illumination["+X"], [1.0, 0.4])
        np.testing.assert_allclose(faces.irradiance_w_m2["+X"], [flux, flux * 0.4])
        for face in ("-X", "+Y", "-Y", "+Z", "-Z"):
            np.testing.assert_allclose(faces.illumination[face], 0.0)
            np.testing.assert_allclose(faces.irradiance_w_m2[face], 0.0)

        sc_recorder = next(rec for (message, _), rec in zip(sim.calls, sim.recorders) if message is sc)
        self.assertTrue(np.isnan(sc_recorder.nonConservativeAccelpntB_B[0]).all())
        np.testing.assert_array_equal(imu.time_ns, times)
        np.testing.assert_allclose(imu.gyro_rad_s, omega)
        np.testing.assert_allclose(imu.accel_m_s2, [[0.0, 0.0, 0.0], [1.5, -2.5, 3.5]])
        self.assertTrue(np.isfinite(imu.accel_m_s2).all())

    def test_read_mag_eclipse_and_pmac(self):
        mag = Message("mag")
        eclipse = Message("eclipse")
        pm = Message("pm")
        rod_t = Message("rod_t")
        rod_h = Message("rod_h")
        signals = _signals(
            mag_field=mag,
            eclipse=eclipse,
            pm_torque=pm,
            rod_torques={"X1": rod_t},
            rod_hysteresis={"X1": rod_h},
        )
        sim = FakeSim(signals)
        mag_h = record_mag(sim, every_s=1.0)
        ecl_h = record_eclipse(sim, every_s=1.0)
        pmac_h = record_pmac(sim, every_s=1.0)

        _load(
            sim,
            [0, _NS],
            {
                mag: {"magField_N": np.array([[2e-5, 0.0, 0.0], [0.0, 3e-5, 0.0]])},
                eclipse: {"shadowFactor": np.array([1.0, 0.0])},
                pm: {"torqueRequestBody": np.array([[1e-6, 0.0, 0.0], [0.0, 2e-6, 0.0]])},
                rod_t: {"torqueRequestBody": np.array([[2e-7, 0.0, 0.0], [-2e-7, 0.0, 0.0]])},
                rod_h: {"H": np.array([5.0, 6.0]), "M": np.array([0.01, 0.02])},
            },
        )

        mag_data = mag_h.read()
        ecl_data = ecl_h.read()
        pmac_data = pmac_h.read()
        np.testing.assert_allclose(mag_data.B_mag, [2e-5, 3e-5])
        np.testing.assert_array_equal(ecl_data.eclipsed, [False, True])
        np.testing.assert_allclose(
            pmac_data.perm_magnet_torque,
            [[1e-6, 0.0, 0.0], [0.0, 2e-6, 0.0]],
        )
        np.testing.assert_allclose(pmac_data.rods["X1"].H, [5.0, 6.0])
        np.testing.assert_allclose(pmac_data.rods["X1"].M, [0.01, 0.02])

    def test_later_imu_nan_is_rejected_after_the_tick_zero_guard(self):
        signals = _signals()
        sim = FakeSim(signals)
        imu_h = record_imu(sim, every_s=1.0)
        _load(
            sim,
            [0, _NS],
            {
                signals.sc_state: {
                    "omega_BN_B": np.zeros((2, 3)),
                    "nonConservativeAccelpntB_B": np.array(
                        [[np.nan, np.nan, np.nan], [np.nan, 0.0, 0.0]]
                    ),
                }
            },
        )
        with self.assertRaisesRegex(ValueError, "specific force must be finite"):
            imu_h.read()

    def test_read_sun_position(self):
        sun = Message("sun")
        sim = FakeSim(_signals(sun_state=sun))
        handle = record_sun(sim, every_s=1.0)
        position = np.array([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
        _load(sim, [0, _NS], {sun: {"PositionVector": position}})
        data = handle.read()
        np.testing.assert_allclose(data.t, [0.0, 1.0])
        np.testing.assert_allclose(data.r_SN_N, position)

    def test_empty_recorder_raises_on_read(self):
        sim = FakeSim(_signals())
        att_h = record_attitude(sim, every_s=1.0)
        with self.assertRaisesRegex(ValueError, "simulation produced no samples"):
            att_h.read()


if __name__ == "__main__":
    unittest.main()
