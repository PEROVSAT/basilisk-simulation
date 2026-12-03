#!/usr/bin/env python3
"""Watch and display live PEROVSAT status snapshots in a terminal."""

from __future__ import annotations

import argparse
from pathlib import Path
import time


def main() -> None:
    parser = argparse.ArgumentParser(description="Watch live PEROVSAT telemetry snapshot.")
    parser.add_argument("path", nargs="?", default=".build/status.txt", help="Snapshot file path")
    parser.add_argument("--interval", type=float, default=0.2, help="Polling interval in seconds")
    args = parser.parse_args()

    target = Path(args.path)
    last_mtime: float | None = None
    last_stale_s: int | None = None
    waiting = False

    while True:
        if not target.exists():
            if not waiting:
                print(f"Waiting for {target}...")
                waiting = True
                last_mtime = None
                last_stale_s = None
            time.sleep(args.interval)
            continue

        waiting = False
        try:
            mtime = target.stat().st_mtime
            age_s = time.time() - mtime
            stale_s = int(age_s) if age_s > 3.0 else None
            if mtime != last_mtime or stale_s != last_stale_s:
                text = target.read_text(encoding="utf-8")
                footer = f"\n(stale - {stale_s}s ago)\n" if stale_s is not None else ""
                print(f"\033[2J\033[H{text.rstrip()}\n{footer}", end="", flush=True)
                last_mtime = mtime
                last_stale_s = stale_s
        except OSError:
            pass
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print()
