"""Earth magnetic field and sunlight shadow.

Both models read spacecraft and planet state and write a message. Neither
applies a force. ``sim.py`` decides whether to build them and when they run.
"""

from __future__ import annotations

from typing import Any

from Basilisk.simulation import eclipse, magneticFieldWMM
from Basilisk.utilities.supportDataTools.dataFetcher import DataFile, get_path


def build_wmm(
    sc_state: Any,
    earth_state: Any,
    epoch_msg: Any,
) -> magneticFieldWMM.MagneticFieldWMM:
    """World Magnetic Model at the vehicle.

    The inertial field message other subsystems subscribe to is
    ``envOutMsgs[0]``.
    """
    mag = magneticFieldWMM.MagneticFieldWMM()
    mag.ModelTag = "WMM"
    mag.configureWMMFile(str(get_path(DataFile.MagneticFieldData.WMM)))
    mag.addSpacecraftToModel(sc_state)
    mag.planetPosInMsg.subscribeTo(earth_state)
    mag.epochInMsg.subscribeTo(epoch_msg)
    return mag


def build_eclipse(
    sc_state: Any,
    sun_state: Any,
    earth_state: Any,
) -> eclipse.Eclipse:
    """Sun/Earth shadow factor for this one spacecraft.

    The illumination message the panels subscribe to is ``eclipseOutMsgs[0]``.
    """
    ecl = eclipse.Eclipse()
    ecl.ModelTag = "Eclipse"
    ecl.sunInMsg.subscribeTo(sun_state)
    ecl.addSpacecraftToModel(sc_state)
    ecl.addPlanetToModel(earth_state)
    return ecl
