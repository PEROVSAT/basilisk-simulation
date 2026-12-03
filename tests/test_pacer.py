"""Unit tests for wall-clock pacing (no Basilisk required)."""

from __future__ import annotations

import sys
import threading
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat.config import PaceConfig
from perovsat.pacer import Pacer, PaceStats


class PacerTests(unittest.TestCase):
    def test_stats_before_start_and_wait_requires_start(self):
        pacer = Pacer(PaceConfig())
        self.assertEqual(pacer.overruns, 0)
        self.assertEqual(
            pacer.stats(),
            PaceStats(
                factor=1.0,
                ticks=0,
                overruns=0,
                max_lag_s=0.0,
                avg_jitter_s=0.0,
                max_jitter_s=0.0,
            ),
        )
        self.assertEqual(
            pacer.summary(),
            "[pacer] 1x | 0 ticks | 0 overruns (>0.100 s) | max lag 0.000 s | avg jitter 0.00 ms",
        )
        with self.assertRaisesRegex(RuntimeError, "Pacer.start"):
            pacer.wait_until(1_000_000)

    def test_one_times_and_two_times_pacing_and_jitter_stats(self):
        clock_ns = [1_000_000_000]
        sleeps: list[float] = []
        wake_errors_ns = iter([2_000_000, 6_000_000])

        def fake_monotonic_ns() -> int:
            return clock_ns[0]

        def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock_ns[0] += round(seconds * 1e9) + next(wake_errors_ns)

        with (
            patch("perovsat.pacer.time.monotonic_ns", side_effect=fake_monotonic_ns),
            patch("perovsat.pacer.time.sleep", side_effect=fake_sleep),
        ):
            pacer = Pacer(PaceConfig(factor=1.0, max_lag_s=0.1))
            pacer.start()
            clock_ns[0] += 10_000_000
            self.assertTrue(pacer.wait_until(100_000_000))
            clock_ns[0] += 10_000_000
            self.assertTrue(pacer.wait_until(200_000_000))

        self.assertEqual(len(sleeps), 2)
        self.assertAlmostEqual(sleeps[0], 0.090, places=9)
        self.assertAlmostEqual(sleeps[1], 0.088, places=9)
        self.assertEqual(pacer.overruns, 0)
        stats = pacer.stats()
        self.assertEqual(stats.factor, 1.0)
        self.assertEqual(stats.ticks, 2)
        self.assertEqual(stats.overruns, 0)
        self.assertEqual(stats.max_lag_s, 0.0)
        self.assertAlmostEqual(stats.avg_jitter_s, 0.004, places=9)
        self.assertAlmostEqual(stats.max_jitter_s, 0.006, places=9)
        self.assertEqual(
            pacer.summary(),
            "[pacer] 1x | 2 ticks | 0 overruns (>0.100 s) | max lag 0.000 s | avg jitter 4.00 ms",
        )

        clock_ns[0] = 5_000_000_000
        sleeps.clear()
        wake_errors_ns = iter([1_000_000])
        with (
            patch("perovsat.pacer.time.monotonic_ns", side_effect=fake_monotonic_ns),
            patch("perovsat.pacer.time.sleep", side_effect=fake_sleep),
        ):
            fast = Pacer(PaceConfig(factor=2.0, max_lag_s=0.1))
            fast.start()
            self.assertTrue(fast.wait_until(100_000_000))

        self.assertEqual(len(sleeps), 1)
        self.assertAlmostEqual(sleeps[0], 0.050, places=9)
        fast_stats = fast.stats()
        self.assertEqual(fast_stats.factor, 2.0)
        self.assertEqual(fast_stats.ticks, 1)
        self.assertEqual(fast_stats.overruns, 0)
        self.assertEqual(fast_stats.max_lag_s, 0.0)
        self.assertAlmostEqual(fast_stats.avg_jitter_s, 0.001, places=9)
        self.assertAlmostEqual(fast_stats.max_jitter_s, 0.001, places=9)

    def test_overrun_warns_once_and_tracks_max_lag(self):
        clock_ns = [1_000_000_000]
        sleeps: list[float] = []

        def fake_monotonic_ns() -> int:
            return clock_ns[0]

        def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        with (
            patch("perovsat.pacer.time.monotonic_ns", side_effect=fake_monotonic_ns),
            patch("perovsat.pacer.time.sleep", side_effect=fake_sleep),
            warnings.catch_warnings(record=True) as caught,
        ):
            warnings.simplefilter("always")
            pacer = Pacer(PaceConfig(factor=1.0, max_lag_s=0.05))
            pacer.start()

            clock_ns[0] = 1_040_000_000
            self.assertTrue(pacer.wait_until(10_000_000))
            self.assertAlmostEqual(pacer.stats().max_lag_s, 0.030, places=9)
            self.assertEqual(pacer.overruns, 0)

            clock_ns[0] = 1_110_000_000
            self.assertTrue(pacer.wait_until(20_000_000))
            self.assertAlmostEqual(pacer.stats().max_lag_s, 0.090, places=9)
            self.assertEqual(pacer.overruns, 1)

            # A smaller lag later must not reduce max_lag_s.
            clock_ns[0] = 1_080_000_000
            self.assertTrue(pacer.wait_until(30_000_000))
            self.assertAlmostEqual(pacer.stats().max_lag_s, 0.090, places=9)
            self.assertEqual(pacer.overruns, 1)

            clock_ns[0] = 1_130_000_000
            self.assertTrue(pacer.wait_until(40_000_000))
            self.assertAlmostEqual(pacer.stats().max_lag_s, 0.090, places=9)
            self.assertEqual(pacer.overruns, 2)

        self.assertEqual(sleeps, [])
        runtime = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(len(runtime), 1)
        self.assertIn("exceeds limit", str(runtime[0].message))
        self.assertIn("0.050", str(runtime[0].message))
        stats = pacer.stats()
        self.assertEqual(stats.ticks, 4)
        self.assertEqual(stats.overruns, 2)
        self.assertAlmostEqual(stats.max_lag_s, 0.090, places=9)
        self.assertAlmostEqual(
            stats.avg_jitter_s,
            (0.030 + 0.090 + 0.050 + 0.090) / 4.0,
            places=9,
        )
        self.assertAlmostEqual(stats.max_jitter_s, 0.090, places=9)
        self.assertEqual(
            pacer.summary(),
            "[pacer] 1x | 4 ticks | 2 overruns (>0.050 s) | max lag 0.090 s | avg jitter 65.00 ms",
        )

    def test_stop_event_cancels_wait_without_incrementing_ticks(self):
        stop = threading.Event()
        timer = threading.Timer(0.02, stop.set)
        pacer = Pacer(PaceConfig(factor=1.0, max_lag_s=0.5))
        pacer.start()
        timer.start()
        try:
            resumed = pacer.wait_until(10_000_000_000, stop_event=stop)
        finally:
            timer.cancel()

        self.assertFalse(resumed)
        self.assertEqual(pacer.stats().ticks, 0)


if __name__ == "__main__":
    unittest.main()
