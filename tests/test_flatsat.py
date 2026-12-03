"""Host-side tests for the FlatSat command line. No Basilisk."""

from __future__ import annotations

import argparse
import io
import math
import sys
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat import defaults
from perovsat.config import sec_to_ns
from perovsat.observations.faces import mrp_to_dcm
from runners.flatsat.run import (
    build_config,
    build_scenario,
    euler321_deg_to_mrp,
    format_spice_utc,
    hz_to_step_s,
    parse_args,
    parse_bridge,
    parse_hz,
    parse_rotation,
    parse_utc,
    unix_ns,
)

# 2026-06-21 12:00:00 UTC.
_EPOCH = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)
_EPOCH_NS = 1_782_043_200_000_000_000
_PITCH_90 = math.tan(math.pi / 8.0)


def _euler321_dcm(yaw_deg: float, pitch_deg: float, roll_deg: float) -> np.ndarray:
    """Basilisk ``euler3212C``: yaw, pitch, roll in degrees."""
    yaw, pitch, roll = (math.radians(v) for v in (yaw_deg, pitch_deg, roll_deg))
    c1, s1 = math.cos(yaw), math.sin(yaw)
    c2, s2 = math.cos(pitch), math.sin(pitch)
    c3, s3 = math.cos(roll), math.sin(roll)
    return np.array(
        [
            [c2 * c1, c2 * s1, -s2],
            [s3 * s2 * c1 - c3 * s1, s3 * s2 * s1 + c3 * c1, s3 * c2],
            [c3 * s2 * c1 + s3 * s1, c3 * s2 * s1 - s3 * c1, c3 * c2],
        ]
    )


class UtcTests(unittest.TestCase):
    def test_iso_and_spice_name_the_same_epoch(self):
        for text in (
            "2026-06-21T12:00:00Z",
            "2026-06-21T12:00:00z",
            "2026-06-21T14:00:00+02:00",
            "2026 JUN 21 12:00:00.0 (UTC)",
            defaults.EPOCH_UTC,
        ):
            with self.subTest(text=text):
                moment = parse_utc(text)
                self.assertEqual(moment, _EPOCH)
                self.assertEqual(format_spice_utc(moment), "2026 JUN 21 12:00:00.0 (UTC)")
                self.assertEqual(unix_ns(moment), _EPOCH_NS)

    def test_fractional_seconds(self):
        moment = parse_utc("2026-06-21T12:00:00.5Z")
        self.assertEqual(format_spice_utc(moment), "2026 JUN 21 12:00:00.5 (UTC)")
        self.assertEqual(unix_ns(moment), _EPOCH_NS + 500_000_000)

        moment = parse_utc("2026 JUN 21 12:00:00.000001 (UTC)")
        self.assertEqual(unix_ns(moment), _EPOCH_NS + 1_000)

    def test_rejects_ambiguous_and_invalid_times(self):
        for text in (
            "2026-06-21T12:00:00",
            "nope",
            "2026 FOO 21 12:00:00.0 (UTC)",
            "2026 JUN 21 12:00:00.1234567 (UTC)",
        ):
            with self.subTest(text=text), self.assertRaises(argparse.ArgumentTypeError):
                parse_utc(text)


class RotationTests(unittest.TestCase):
    def test_principal_axes_match_the_short_mrp(self):
        np.testing.assert_allclose(euler321_deg_to_mrp(0, 0, 0), (0, 0, 0), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(0, 90, 0), (0, _PITCH_90, 0), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(90, 0, 0), (0, 0, _PITCH_90), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(0, 0, 90), (_PITCH_90, 0, 0), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(0, -90, 0), (0, -_PITCH_90, 0), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(180, 0, 0), (0, 0, 1), atol=1e-12)
        np.testing.assert_allclose(euler321_deg_to_mrp(360, 0, 0), (0, 0, 0), atol=1e-12)

        # +90 deg pitch: inertial +X lands on body +Z.
        turned = mrp_to_dcm(np.array(euler321_deg_to_mrp(0, 90, 0)))
        np.testing.assert_allclose(turned @ np.array([1.0, 0.0, 0.0]), [0.0, 0.0, 1.0], atol=1e-12)

    def test_round_trip_through_the_project_dcm(self):
        for angles in ((10, -20, 30), (0, 90, 45), (-15, 0, 180), (120, -35, 10)):
            with self.subTest(angles=angles):
                sigma = euler321_deg_to_mrp(*angles)
                np.testing.assert_allclose(mrp_to_dcm(np.array(sigma)), _euler321_dcm(*angles), atol=1e-12)


class RateTests(unittest.TestCase):
    def test_integer_nanosecond_period(self):
        self.assertEqual(hz_to_step_s(10), 0.1)
        step = hz_to_step_s(30)
        self.assertEqual(sec_to_ns(step), round(1_000_000_000 / 30))

    def test_rejects_non_positive_rates(self):
        for value in (0, -1, float("nan"), float("inf"), 1e12):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                hz_to_step_s(value)


class CommandLineTests(unittest.TestCase):
    def test_defaults_keep_the_vehicle_and_tip_off(self):
        scenario = build_scenario(parse_args([]))
        cfg = build_config(scenario)

        self.assertEqual(scenario.epoch_utc, defaults.EPOCH_UTC)
        self.assertEqual(scenario.epoch_ns, _EPOCH_NS)
        self.assertIsNone(scenario.sigma_bn)
        self.assertIsNone(scenario.imu_hz)
        self.assertEqual(scenario.bridge, ("127.0.0.1", 4242))
        self.assertEqual(cfg.name, "flatsat")
        self.assertEqual(cfg.initial.sigma_bn, defaults.INITIAL_SIGMA_BN)
        self.assertEqual(cfg.initial.omega_b_rad_s, defaults.INITIAL_OMEGA_B_RAD_S)
        self.assertEqual(cfg.vehicle.mass_kg, defaults.MASS_KG)
        self.assertEqual(cfg.orbit.altitude_km, defaults.ORBIT_ALTITUDE_KM)
        self.assertIsNotNone(cfg.permanent_magnet)
        self.assertIsNotNone(cfg.power)
        self.assertEqual(cfg.time.step_s, defaults.STEP_S)
        self.assertIsNone(cfg.time.duration_s)
        assert cfg.time.pace is not None
        self.assertEqual(cfg.time.pace.factor, 1.0)

    def test_flags_set_epoch_attitude_rate_and_bridge(self):
        scenario = build_scenario(
            parse_args(
                [
                    "--utc",
                    "2026-09-01T12:00:00Z",
                    "--imu",
                    "10",
                    "--rotation",
                    "0, 90, 0",
                    "--bridge",
                    "[::1]:9000",
                ]
            )
        )
        cfg = build_config(scenario)

        self.assertEqual(scenario.epoch_utc, "2026 SEP 01 12:00:00.0 (UTC)")
        self.assertEqual(scenario.imu_hz, 10.0)
        self.assertEqual(scenario.bridge, ("::1", 9000))
        self.assertEqual(cfg.time.step_s, 0.1)
        self.assertEqual(cfg.initial.epoch_utc, scenario.epoch_utc)
        np.testing.assert_allclose(cfg.initial.sigma_bn, (0, _PITCH_90, 0), atol=1e-12)
        self.assertEqual(cfg.initial.omega_b_rad_s, defaults.INITIAL_OMEGA_B_RAD_S)

    def test_rejects_bad_flags(self):
        for argv in (
            ["--imu", "0"],
            ["--rotation", "1,2"],
            ["--rotation", "nan,0,0"],
            ["--bridge", "4242"],
            ["--bridge", "127.0.0.1:0"],
            ["--utc", "yesterday"],
        ):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                with redirect_stderr(io.StringIO()):
                    parse_args(argv)

    def test_type_errors(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_hz("fast")
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_rotation("1,2,nope")
        with self.assertRaises(argparse.ArgumentTypeError):
            parse_bridge("host:not-a-port")


if __name__ == "__main__":
    unittest.main()
