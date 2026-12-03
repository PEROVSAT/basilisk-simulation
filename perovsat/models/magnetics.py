"""Permanent magnet and hysteresis rods.

Effectors are attached to the spacecraft here so the integrator can call
them on substeps. ``sim.py`` still schedules each enabled effector on the
task. Compiled plugins are imported only when a magnet or a rod is enabled.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import pi
from typing import Any

import numpy as np

from perovsat.config import HysteresisRodsConfig, Vec3


@dataclass(frozen=True)
class MagneticsAssembly:
    """Magnetic effectors attached to the hub.

    ``magnet`` is a ``PermanentMagnet`` when that effector is enabled, otherwise
    ``None``. ``rods`` maps each rod tag to its ``HysteresisRods`` effector and
    is empty when rods are disabled.
    """

    magnet: Any | None
    rods: dict[str, Any]


def build_magnetics(
    permanent_magnet: Vec3 | None,
    hysteresis_rods: HysteresisRodsConfig | None,
    sc: Any,
    mag_field_msg: Any,
) -> MagneticsAssembly:
    """Attach the enabled magnetic effectors to the Basilisk spacecraft ``sc``.

    ``mag_field_msg`` is the WMM field (``MagneticFieldWMM.envOutMsgs[0]``).
    With both effectors disabled this returns an empty assembly and does not
    import ``perovsat_plugins``.
    """
    if permanent_magnet is None and hysteresis_rods is None:
        return MagneticsAssembly(magnet=None, rods={})

    # messaging loads first so the SWIG wrappers register their custom
    # message types. Imported only when an effector is enabled.
    try:
        import perovsat_plugins.messaging  # noqa: F401
        from perovsat_plugins.hysteresisRods import HysteresisRods
        from perovsat_plugins.permanentMagnet import PermanentMagnet
    except ImportError as exc:
        raise ImportError(
            "Compiled PMAC plugins not found; run 'make plugins' "
            "to build perovsat_plugins."
        ) from exc

    magnet = None
    if permanent_magnet is not None:
        magnet = PermanentMagnet()
        magnet.ModelTag = "PermanentMagnet"
        magnet.magDipole_B = np.array(permanent_magnet, dtype=float)
        magnet.magFieldInMsg.subscribeTo(mag_field_msg)
        # Dipole torque on the hub. The magnet adds no integrator state.
        sc.addDynamicEffector(magnet)

    rods: dict[str, Any] = {}
    if hysteresis_rods is not None:
        # One cylinder volume for every rod. Bs/Br/Hc are as-installed.
        volume = pi * (hysteresis_rods.diameter_m / 2.0) ** 2 * hysteresis_rods.length_m
        for spec in hysteresis_rods.rods:
            material = spec.material
            axis = np.array(spec.axis, dtype=float)
            rod = HysteresisRods()
            rod.ModelTag = spec.tag
            rod.Bs = material.Bs
            rod.Br = material.Br
            rod.Hc = material.Hc
            rod.M0 = material.M0
            rod.V = volume
            rod.u_B = axis / np.linalg.norm(axis)
            rod.magFieldInMsg.subscribeTo(mag_field_msg)
            # The rod magnetization is an integrated state.
            sc.addStateEffector(rod)
            rods[spec.tag] = rod

    return MagneticsAssembly(magnet=magnet, rods=rods)
