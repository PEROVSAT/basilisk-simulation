"""Two orbits of six-face solar illumination with the power system off.

Face irradiance is attitude, Sun direction, and eclipse. It does not read
the panels or the battery, so ``Config(power=None, eclipse=True)``
feeds ``record_faces``.
"""

from pathlib import Path

import numpy as np

from perovsat import Config, Simulation, TimeConfig
from perovsat.observations.faces import FACE_NORMALS
from perovsat.recording import record_faces
from experiments.plotting import plot_face_irradiance

HERE = Path(__file__).resolve().parent
# ISS-like period is about 5,580 s. 11,200 s is a little over two orbits
# and lands on the 5 s task step and the 10 s recording period.
DURATION_S = 11_200.0


def main() -> None:
    out = HERE / "output"
    cfg = Config(
        name="illumination",
        power=None,
        eclipse=True,
        time=TimeConfig(step_s=5.0, duration_s=DURATION_S),
    )
    sim = Simulation(cfg)
    faces_handle = record_faces(sim, every_s=10.0)

    result = sim.run()
    if result.status != "complete":
        raise SystemExit(f"illumination run {result.status}")

    faces = faces_handle.read()
    plot_face_irradiance(faces, out)

    print("Peak irradiance")
    irradiance = faces.irradiance_w_m2
    names = [name for name in FACE_NORMALS if name in irradiance]
    names.extend(name for name in irradiance if name not in names)
    for name in names:
        print(f"  {name}: {float(np.max(irradiance[name])):.1f} W/m²")


if __name__ == "__main__":
    main()
