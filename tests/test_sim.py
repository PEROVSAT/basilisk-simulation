"""Real-Basilisk tests for simulation orchestration, pacing, and smoke runs."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

_HAS_BASILISK = importlib.util.find_spec("Basilisk") is not None
_HAS_PROTOCOL = importlib.util.find_spec("perovsat_protocol") is not None

from perovsat.config import (
    Config,
    PaceConfig,
    TimeConfig,
)
from perovsat.pacer import Pacer, PaceStats
from perovsat.signals import Stage

if _HAS_BASILISK:
    from perovsat.recording import (
        record_attitude,
        record_eclipse,
        record_faces,
        record_imu,
        record_mag,
        record_pmac,
        record_power,
    )
    from perovsat.sim import Simulation, run
    from perovsat.vizard import attach_vizard

if _HAS_BASILISK and _HAS_PROTOCOL:
    from perovsat_protocol import ImuStimulus, decode_frame

    from perovsat.hitl.bridge import MAX_FRAME_LEN, SOF, BridgeClient, crc16_ccitt_false
    from perovsat.hitl.imu import ImuStimulusModel


def _dynamics_config(
    *,
    duration_s: float | None,
    step_s: float = 0.5,
    pace: PaceConfig | None = None,
) -> Config:
    return Config(
        permanent_magnet=None,
        hysteresis_rods=None,
        power=None,
        time=TimeConfig(
            step_s=step_s,
            duration_s=duration_s,
            pace=pace,
        ),
    )


@unittest.skipUnless(_HAS_BASILISK, "Basilisk is not installed")
class SimulationOrchestrationTests(unittest.TestCase):
    def test_stage_priorities(self):
        self.assertEqual(
            [(stage.name, int(stage)) for stage in Stage],
            [
                ("DYNAMICS", 600),
                ("EPHEMERIS", 500),
                ("ENVIRONMENT", 400),
                ("EFFECTORS", 300),
                ("POWER_NODES", 200),
                ("BATTERY", 100),
                ("OBSERVE", 50),
                ("OUTPUT", 0),
            ],
        )

    def test_record_deduplicates_by_message_and_period(self):
        sim = Simulation(_dynamics_config(duration_s=0.5))
        rec_a = sim.record(sim.signals.sc_state, 500_000_000)
        rec_b = sim.record(sim.signals.sc_state, 500_000_000)
        rec_c = sim.record(sim.signals.sc_state, 1_000_000_000)
        self.assertIs(rec_a, rec_b)
        self.assertIsNot(rec_a, rec_c)

    def test_paced_stop_executes_no_tick_after_the_event(self):
        original = Pacer.wait_until
        stop = threading.Event()

        def wait_until(self, next_sim_ns, *, stop_event=None):
            stop.set()
            return original(self, next_sim_ns, stop_event=stop_event)

        cfg = _dynamics_config(duration_s=2.0, pace=PaceConfig(factor=4.0))
        buf = io.StringIO()
        with (
            patch.object(Pacer, "wait_until", wait_until),
            contextlib.redirect_stdout(buf),
        ):
            sim = Simulation(cfg)
            result = sim.run(stop_event=stop)

        self.assertEqual(int(sim.bsk.TotalSim.CurrentNanos), 0)
        self.assertEqual(result.status, "interrupted")
        self.assertEqual(result.sim_time_s, 0.0)
        self.assertIsInstance(result.pacer, PaceStats)
        assert result.pacer is not None
        self.assertEqual(result.pacer.factor, 4.0)
        self.assertEqual(result.pacer.ticks, 0)
        self.assertIn("[pacer] 4x | 0 ticks", buf.getvalue())

    def test_paced_run_prints_summary_at_end(self):
        cfg = _dynamics_config(duration_s=0.1, step_s=0.05, pace=PaceConfig(factor=10.0))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            result = run(cfg)

        self.assertEqual(result.status, "complete")
        assert result.pacer is not None
        self.assertEqual(result.pacer.ticks, 2)
        self.assertIn("[pacer] 10x | 2 ticks |", buf.getvalue())


@unittest.skipUnless(_HAS_BASILISK, "Basilisk is not installed")
class BasiliskSmokeTests(unittest.TestCase):
    def test_two_second_run_with_full_physics_and_with_dynamics_only(self):
        cases = (
            ("full", Config(time=TimeConfig(duration_s=2.0))),
            (
                "dynamics",
                Config(
                    permanent_magnet=None,
                    hysteresis_rods=None,
                    power=None,
                    time=TimeConfig(duration_s=2.0),
                ),
            ),
        )
        for name, cfg in cases:
            with self.subTest(physics=name):
                result = run(cfg)
                self.assertEqual(result.status, "complete")
                self.assertEqual(result.sim_time_s, 2.0)

    def test_all_recording_channels_and_solar_panel_cross_check(self):
        cfg = Config(time=TimeConfig(step_s=0.5, duration_s=2.0))
        sim = Simulation(cfg)
        att_h = record_attitude(sim, every_s=0.5)
        mag_h = record_mag(sim, every_s=0.5)
        ecl_h = record_eclipse(sim, every_s=0.5)
        pmac_h = record_pmac(sim, every_s=0.5)
        pwr_h = record_power(sim, every_s=0.5)
        faces_h = record_faces(sim, every_s=0.5)
        imu_h = record_imu(sim, every_s=0.5)

        result = sim.run()
        self.assertEqual(result.status, "complete")

        attitude = att_h.read()
        mag = mag_h.read()
        eclipse = ecl_h.read()
        pmac = pmac_h.read()
        power = pwr_h.read()
        faces = faces_h.read()
        imu = imu_h.read()

        np.testing.assert_array_equal(
            imu.time_ns,
            [0, 500_000_000, 1_000_000_000, 1_500_000_000, 2_000_000_000],
        )

        for arr in (
            attitude.sigma_BN,
            attitude.omega_B,
            attitude.r_BN_N,
            attitude.v_BN_N,
            mag.B_N,
            eclipse.shadow_factor,
            pmac.perm_magnet_torque,
            power.stored_ws,
            imu.gyro_rad_s,
            imu.accel_m_s2,
        ):
            self.assertEqual(arr.shape[0], 5)
            self.assertTrue(np.all(np.isfinite(arr)))

        assert cfg.power is not None
        for panel in cfg.power.panels:
            expected_w = (
                faces.irradiance_w_m2[panel.name] * panel.area_m2 * panel.efficiency
            )
            np.testing.assert_allclose(
                power.panels[panel.name],
                expected_w,
                rtol=1e-4,
                atol=1e-6,
            )

    @unittest.skipUnless(_HAS_PROTOCOL, "perovsat_protocol is not installed")
    def test_bridge_streams_real_imu_frames_from_basilisk(self):
        received = bytearray()
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def accept_and_drain() -> None:
            try:
                conn, _ = server.accept()
                with conn:
                    while chunk := conn.recv(4096):
                        received.extend(chunk)
            finally:
                server.close()

        thread = threading.Thread(target=accept_and_drain, daemon=True)
        thread.start()

        cfg = Config(
            permanent_magnet=None,
            hysteresis_rods=None,
            power=None,
            time=TimeConfig(step_s=0.5, duration_s=1.0),
        )
        with BridgeClient(host="127.0.0.1", port=port, queue_size=8) as bridge:
            sim = Simulation(cfg)
            sim.add(ImuStimulusModel(sim.signals.sc_state, bridge), Stage.OUTPUT)
            result = sim.run()
        thread.join(timeout=2.0)

        self.assertEqual(result.status, "complete")
        self.assertEqual(bridge.stats.frames_enqueued, 3)
        self.assertEqual(bridge.stats.frames_sent, 3)
        self.assertEqual(bridge.stats.write_errors, 0)
        self.assertIsNone(bridge.stats.last_error)

        # Unwrap envelopes and decode each frame with perovsat_protocol.
        decoded = []
        buf = memoryview(received)
        idx = 0
        while idx < len(buf):
            self.assertEqual(buf[idx], SOF)
            length = buf[idx + 1]
            self.assertTrue(1 <= length <= MAX_FRAME_LEN)
            raw = bytes(buf[idx + 2 : idx + 2 + length])
            crc = int.from_bytes(buf[idx + 2 + length : idx + 4 + length], "little")
            self.assertEqual(crc, crc16_ccitt_false(raw))
            decoded.append(decode_frame(raw))
            idx += 4 + length
        self.assertEqual(idx, len(buf))
        self.assertEqual(len(decoded), 3)
        for expected_seq, frame in enumerate(decoded):
            self.assertIsInstance(frame.body, ImuStimulus)
            self.assertEqual(frame.body.sequence, expected_seq)

    def test_vizard_save_in_real_basilisk(self):
        from Basilisk.utilities import vizSupport

        if not vizSupport.vizFound:
            self.skipTest("Basilisk Vizard support is not available")

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            cfg = Config(time=TimeConfig(step_s=0.5, duration_s=1.0))
            sim = Simulation(cfg)
            attach_vizard(sim, save_dir=directory, name="smoke")
            result = sim.run()

            self.assertEqual(result.status, "complete")
            saved_files = [p for p in directory.rglob("*") if p.is_file() and p.stat().st_size > 0]
            self.assertGreater(len(saved_files), 0)


if __name__ == "__main__":
    unittest.main()
