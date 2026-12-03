"""Three-day power budget of the full vehicle.

Magnetics and power both stay on. Only attitude and power are recorded,
in memory, every 10 s.
"""

from pathlib import Path

from perovsat import Config, Simulation, TimeConfig
from perovsat.recording import record_attitude, record_power
from experiments.plotting import plot_detumble_curve, plot_power_by_sink, plot_power_history

HERE = Path(__file__).resolve().parent


def main() -> None:
    out = HERE / "output"
    cfg = Config(
        name="power",
        time=TimeConfig(step_s=1.0, duration_s=3 * 86400.0),
    )
    sim = Simulation(cfg)
    att = record_attitude(sim, every_s=10.0)
    pwr = record_power(sim, every_s=10.0)

    result = sim.run()
    if result.status != "complete":
        raise SystemExit(f"power run {result.status}")

    power = pwr.read()
    plot_power_history(power, out)
    plot_power_by_sink(power, out)
    plot_detumble_curve(att.read(), out)

    soc = power.soc
    print(f"SOC {soc[0] * 100:.1f}% -> {soc[-1] * 100:.1f}%")
    print(
        f"Mean generation {power.generation_w.mean():.3f} W, "
        f"mean load {power.consumption_w.mean():.3f} W"
    )


if __name__ == "__main__":
    main()
