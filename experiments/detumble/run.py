"""60-day passive magnetic detumble.

Power is off. In-memory recording captures attitude, magnetic field, and
PMAC. Vizard saves a playback file. Plots are written beside the file.
"""

from pathlib import Path

from perovsat import Config, Simulation, TimeConfig
from perovsat.recording import record_attitude, record_mag, record_pmac
from perovsat.vizard import attach_vizard
from experiments.plotting import (
    plot_detumble_curve,
    plot_hysteresis_loops,
    plot_magnetic_field,
    plot_rod_torques,
)

HERE = Path(__file__).resolve().parent


def main() -> None:
    out = HERE / "output"
    cfg = Config(
        name="detumble",
        power=None,
        # 10 s task; the integrator still substeps. Samples every 20 s.
        time=TimeConfig(step_s=10.0, duration_s=60 * 86400.0),
    )
    sim = Simulation(cfg)
    att = record_attitude(sim, every_s=20.0)
    mag = record_mag(sim, every_s=20.0)
    pmac = record_pmac(sim, every_s=20.0)
    attach_vizard(sim, save_dir=out, name="detumble")

    result = sim.run()
    if result.status != "complete":
        raise SystemExit(f"detumble run {result.status}")

    pmac_data = pmac.read()
    plot_detumble_curve(att.read(), out)
    plot_magnetic_field(mag.read(), out)
    plot_hysteresis_loops(pmac_data, out)
    plot_rod_torques(pmac_data, out)


if __name__ == "__main__":
    main()
