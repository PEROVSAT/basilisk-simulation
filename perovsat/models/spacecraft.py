"""Spacecraft hub, Earth gravity, and SPICE ephemeris.

Builds the vehicle and the planet-state messages every other subsystem reads.
The returned assembly is inert until ``sim.py`` schedules it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from Basilisk.simulation import spacecraft, spiceInterface, svIntegrators
from Basilisk.utilities import macros, orbitalMotion, simIncludeGravBody

from perovsat.config import InitialStateConfig, OrbitConfig, VehicleConfig


@dataclass(frozen=True)
class SpacecraftAssembly:
    """PEROVSAT hub, ephemeris messages, and the SWIG owners ``sim.py`` retains.

    ``integrator`` and ``grav_factory`` are not task models. Basilisk stores
    raw C++ pointers to the RKF45 stepper and to the gravity factory, which
    owns ``epochMsg``. Returning both lets ``sim.py`` keep the Python wrappers
    alive for the run; collecting them frees those pointers mid-step.
    """

    spacecraft: spacecraft.Spacecraft
    integrator: svIntegrators.svIntegratorRKF45
    grav_factory: simIncludeGravBody.gravBodyFactory
    spice: spiceInterface.SpiceInterface
    sc_state: Any  # spacecraft.scStateOutMsg
    sun_state: Any  # spice.planetStateOutMsgs[sun_idx]
    earth_state: Any  # spice.planetStateOutMsgs[earth_idx]
    epoch_msg: Any  # grav_factory.epochMsg
    sun_display_name: str  # grav_factory.gravBodies["sun"].displayName


def build_spacecraft(
    vehicle: VehicleConfig,
    orbit: OrbitConfig,
    initial: InitialStateConfig,
) -> SpacecraftAssembly:
    """Create the PEROVSAT hub on an Earth-centered classical orbit."""
    sc = spacecraft.Spacecraft()
    sc.ModelTag = "PEROVSAT"
    sc.hub.mHub = vehicle.mass_kg
    sc.hub.IHubPntBc_B = [list(row) for row in vehicle.inertia_kgm2]
    # Hub initial MRP and body rate are 3x1 columns, in rad and rad/s.
    sc.hub.sigma_BNInit = [[v] for v in initial.sigma_bn]
    sc.hub.omega_BN_BInit = [[v] for v in initial.omega_b_rad_s]

    integrator = svIntegrators.svIntegratorRKF45(sc)
    sc.setIntegrator(integrator)

    # Earth-centered gravity. The Sun is published so eclipse and the panels
    # share this same ephemeris.
    grav_factory = simIncludeGravBody.gravBodyFactory()
    bodies = grav_factory.createBodies(["earth", "sun"])
    bodies["earth"].isCentralBody = True
    grav_factory.addBodiesTo(sc)

    # epochInMsg=True publishes grav_factory.epochMsg for the magnetic model.
    spice = grav_factory.createSpiceInterface(time=initial.epoch_utc, epochInMsg=True)
    spice.zeroBase = "earth"

    # ClassicElements: a [m], e [-], i / Omega / omega / f [rad].
    oe = orbitalMotion.ClassicElements()
    oe.a = (orbit.r_earth_km + orbit.altitude_km) * 1e3
    oe.e = orbit.eccentricity
    oe.i = orbit.inclination_deg * macros.D2R
    oe.Omega = orbit.raan_deg * macros.D2R
    oe.omega = orbit.aop_deg * macros.D2R
    oe.f = orbit.true_anomaly_deg * macros.D2R
    rN, vN = orbitalMotion.elem2rv(grav_factory.gravBodies["earth"].mu, oe)
    sc.hub.r_CN_NInit = rN
    sc.hub.v_CN_NInit = vN

    names = grav_factory.spicePlanetNames
    earth_idx = names.index("earth")
    sun_idx = names.index("sun")
    return SpacecraftAssembly(
        spacecraft=sc,
        integrator=integrator,
        grav_factory=grav_factory,
        spice=spice,
        sc_state=sc.scStateOutMsg,
        sun_state=spice.planetStateOutMsgs[sun_idx],
        earth_state=spice.planetStateOutMsgs[earth_idx],
        epoch_msg=grav_factory.epochMsg,
        sun_display_name=grav_factory.gravBodies["sun"].displayName,
    )
