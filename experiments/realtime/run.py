"""Short paced run; optionally connect Vizard in Direct Communication mode."""

import argparse
from pathlib import Path

from perovsat.simulation import PerovSatSimulation, RunConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--factor", type=float, default=1)
    parser.add_argument("--timestep", type=float, default=0.5,
                        help="Simulation timestep in seconds (default: 0.5)")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--hide-status", action="store_true", help="Hide Vizard status gauges")
    parser.add_argument("--compact-status", action="store_true", help="Omit wall-clock diagnostics")
    parser.add_argument("--viz-address", default="127.0.0.1",
                        help="Vizard host IP/hostname (no tcp:// prefix or port)")
    parser.add_argument("--viz-timeout", type=float, default=120,
                        help="Seconds to wait for Vizard's TCP listener (default: 120)")
    args = parser.parse_args()
    PerovSatSimulation(RunConfig(
        name="realtime", duration_s=args.duration, timestep_s=args.timestep, realtime=True,
        realtime_factor=args.factor, vizard_live=args.live,
        vizard_address=args.viz_address,
        vizard_timeout_s=args.viz_timeout,
        vizard_status_panel=not args.hide_status,
        vizard_status_diagnostics=not args.compact_status,
        output_dir=Path(__file__).resolve().parent / "output",
    )).run()


if __name__ == "__main__":
    main()
