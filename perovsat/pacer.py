"""Wall-clock pacer for real-time and scaled-time simulation runs."""

from __future__ import annotations

import threading
import time
import warnings
from dataclasses import dataclass

from perovsat.config import PaceConfig


@dataclass(frozen=True)
class PaceStats:
    """Wall-clock pacing statistics for one run."""

    factor: float
    ticks: int
    overruns: int
    max_lag_s: float
    avg_jitter_s: float
    max_jitter_s: float


class Pacer:
    """Pace simulation ticks against ``time.monotonic_ns``."""

    def __init__(self, cfg: PaceConfig) -> None:
        self.cfg = cfg
        self.overruns: int = 0
        self._ticks: int = 0
        self._max_lag_s: float = 0.0
        self._jitter_sum_s: float = 0.0
        self._max_jitter_s: float = 0.0
        self._origin_ns: int | None = None

    def start(self) -> None:
        """Anchor wall-clock time for simulation time 0."""
        self._origin_ns = time.monotonic_ns()

    def wait_until(
        self,
        next_sim_ns: int,
        *,
        stop_event: threading.Event | None = None,
    ) -> bool:
        """Sleep until the wall-clock deadline for ``next_sim_ns``.

        Returns ``False`` if ``stop_event`` is set while waiting.
        """
        if self._origin_ns is None:
            raise RuntimeError("Pacer.start() must be called before wait_until()")

        next_sim_ns = int(next_sim_ns)
        target_ns = self._origin_ns + round(next_sim_ns / self.cfg.factor)
        remaining_ns = target_ns - time.monotonic_ns()
        lag_s = max(0.0, -remaining_ns * 1e-9)
        if lag_s > self._max_lag_s:
            self._max_lag_s = lag_s

        if lag_s > self.cfg.max_lag_s:
            self.overruns += 1
            if self.overruns == 1:
                warnings.warn(
                    f"Real-time lag {lag_s:.3f} s exceeds limit {self.cfg.max_lag_s:.3f} s "
                    f"at sim t={next_sim_ns * 1e-9:.3f} s",
                    RuntimeWarning,
                    stacklevel=2,
                )

        if remaining_ns > 0:
            if stop_event is not None:
                stop_event.wait(remaining_ns * 1e-9)
                if stop_event.is_set():
                    return False
            else:
                time.sleep(remaining_ns * 1e-9)
        elif stop_event is not None and stop_event.is_set():
            return False

        jitter_s = abs(time.monotonic_ns() - target_ns) * 1e-9
        self._ticks += 1
        self._jitter_sum_s += jitter_s
        if jitter_s > self._max_jitter_s:
            self._max_jitter_s = jitter_s
        return True

    def stats(self) -> PaceStats:
        """Return pacing statistics collected so far."""
        return PaceStats(
            factor=self.cfg.factor,
            ticks=self._ticks,
            overruns=self.overruns,
            max_lag_s=self._max_lag_s,
            avg_jitter_s=(self._jitter_sum_s / self._ticks if self._ticks else 0.0),
            max_jitter_s=self._max_jitter_s,
        )

    def summary(self) -> str:
        """Return a concise single-line pacing summary for end-of-run output."""
        stats = self.stats()
        return (
            f"[pacer] {self.cfg.factor:g}x | {stats.ticks} ticks | "
            f"{stats.overruns} overruns (>{self.cfg.max_lag_s:.3f} s) | "
            f"max lag {stats.max_lag_s:.3f} s | "
            f"avg jitter {stats.avg_jitter_s * 1e3:.2f} ms"
        )


__all__ = ["Pacer", "PaceStats"]
