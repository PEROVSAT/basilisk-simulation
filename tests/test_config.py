"""Host-side tests for perovsat.config. No Basilisk."""

from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat.config import (
    HYST_MATERIAL_Z,
    Config,
    ConfigError,
    DeviceSpec,
    DeviceState,
    HystMaterial,
    PaceConfig,
    PowerConfig,
    TimeConfig,
    sec_to_ns,
)


class SecToNsTests(unittest.TestCase):
    def test_converts_positive_durations_to_nanoseconds(self):
        self.assertEqual(sec_to_ns(1e-9), 1)
        self.assertEqual(sec_to_ns(0.5), 500_000_000)
        self.assertEqual(sec_to_ns(3600), 3_600_000_000_000)

    def test_rejects_non_positive_and_non_finite_values(self):
        for value in (0, -1, 1e-12, float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(ConfigError):
                sec_to_ns(value)


class DefaultConfigTests(unittest.TestCase):
    def test_defaults_construct(self):
        cfg = Config()

        self.assertEqual(cfg.name, "perovsat")
        self.assertEqual(cfg.vehicle.mass_kg, 1.2)
        self.assertEqual(cfg.orbit.altitude_km, 420.0)
        self.assertIsNotNone(cfg.permanent_magnet)
        assert cfg.hysteresis_rods is not None
        self.assertEqual(len(cfg.hysteresis_rods.rods), 8)
        self.assertIs(cfg.hysteresis_rods.rods[0].material, HYST_MATERIAL_Z)
        self.assertIsNotNone(cfg.power)
        self.assertFalse(cfg.wmm)
        self.assertFalse(cfg.eclipse)
        self.assertEqual(cfg.time.step_ns, 500_000_000)
        self.assertEqual(cfg.time.duration_ns, 3_600_000_000_000)
        self.assertIsNone(cfg.time.pace)
        self.assertTrue(cfg.needs_wmm())
        self.assertTrue(cfg.needs_eclipse())
        self.assertIsInstance(hash(cfg), int)
        self.assertEqual(hash(cfg), hash(Config()))

    def test_replace(self):
        updated = replace(
            Config(),
            name="detumble-test",
            time=TimeConfig(step_s=1.0, duration_s=10.0),
        )
        self.assertEqual(updated.name, "detumble-test")
        self.assertEqual(updated.time.step_ns, 1_000_000_000)


class DomainInvariantsTests(unittest.TestCase):
    def test_magnetics_invariants(self):
        for kwargs in (
            {"Bs": 0.0, "Br": 0.1, "Hc": 5.0}, {"Bs": 0.5, "Br": 0.1, "Hc": 0.0},
            {"Bs": 0.5, "Br": 0.0, "Hc": 5.0}, {"Bs": 0.5, "Br": 0.5, "Hc": 5.0},
        ):
            with self.assertRaises(ConfigError):
                HystMaterial(**kwargs)

    def test_power_invariants(self):
        with self.assertRaises(ConfigError):
            DeviceSpec("OBC", 1, (DeviceState("a", 1.0, 0.6), DeviceState("b", 1.0, 0.5)))
        with self.assertRaises(ConfigError):
            PowerConfig(battery_capacity_wh=0.0)
        with self.assertRaises(ConfigError):
            PowerConfig(initial_soc=1.2)

    def test_time_and_pace_invariants(self):
        self.assertEqual(PaceConfig(), PaceConfig(factor=1.0, max_lag_s=0.1))
        with self.assertRaises(ConfigError):
            PaceConfig(factor=0.0)

        self.assertIsNone(TimeConfig(duration_s=None).duration_ns)
        with self.assertRaises(ConfigError):
            TimeConfig(step_s=0.5, duration_s=1.2)


class CrossFieldValidationTests(unittest.TestCase):
    def test_needs_wmm(self):
        self.assertTrue(Config().needs_wmm())
        self.assertTrue(Config(permanent_magnet=None).needs_wmm())
        self.assertTrue(Config(hysteresis_rods=None).needs_wmm())
        self.assertFalse(Config(permanent_magnet=None, hysteresis_rods=None).needs_wmm())
        self.assertTrue(Config(permanent_magnet=None, hysteresis_rods=None, wmm=True).needs_wmm())

    def test_needs_eclipse(self):
        self.assertTrue(Config().needs_eclipse())
        self.assertFalse(Config(power=None).needs_eclipse())
        self.assertTrue(Config(power=None, eclipse=True).needs_eclipse())


if __name__ == "__main__":
    unittest.main()
