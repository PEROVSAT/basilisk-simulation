"""Real compiled effectors, isolated from SPICE, WMM, power and orbit.

Missing runtime is a skip; a broken installed plugin is an error, never a skip.
Retain all SWIG owners for the lifetime of each rig.
"""
import importlib.util
import unittest
from types import SimpleNamespace
import numpy as np
from perovsat import config
from .reference_models.hysteresis_reference import Material

NATIVE = importlib.util.find_spec("Basilisk") is not None
native_only = unittest.skipUnless(NATIVE, "NOT RUN: Basilisk runtime unavailable")


class Rig:
    def __init__(self, mode="all", dt=.1, field=(30e-6, 0, 20e-6),
                 sigma=(0, 0, 0), omega=(0, 0, 0)):
        from Basilisk.architecture import messaging
        from Basilisk.simulation import spacecraft, svIntegrators
        from Basilisk.utilities import SimulationBaseClass, macros
        from perovsat.pmac import setup_pmac
        # The plugins only forward-declare their effector bases in SWIG. Use
        # Basilisk's bound base getters to read the actual C++ stage torques.
        self._magnet_torque = spacecraft.DynamicEffector.torqueExternalPntB_B.fget
        self._rod_torque = spacecraft.StateEffector.torqueOnBodyPntB_B.fget
        self.macros = macros
        self.sim = SimulationBaseClass.SimBaseClass()
        self.sim.SetProgressBar(False)
        self.process = self.sim.CreateNewProcess("magneticProcess")
        self.process.addTask(self.sim.CreateNewTask("magneticTask", macros.sec2nano(dt)))
        self.sc = spacecraft.Spacecraft()
        self.sc.hub.mHub = config.MASS_KG
        self.sc.hub.IHubPntBc_B = config.INERTIA_KGM2
        self.sc.hub.sigma_BNInit = list(sigma)
        self.sc.hub.omega_BN_BInit = list(omega)
        self.integrator = svIntegrators.svIntegratorRKF45(self.sc)
        self.sc.setIntegrator(self.integrator)
        self.sim.AddModelToTask("magneticTask", self.sc)
        self.message = messaging.MagneticFieldMsg()
        self.write_field(field)
        self.rods, self.magnet = [], None
        if mode == "all":
            self.stack = setup_pmac(self.sim, self.sc, SimpleNamespace(envOutMsgs=[self.message]),
                                    "magneticTask", macros.sec2nano(dt))
            self.magnet, self.rods = self.stack.magnet, list(self.stack.rods.values())
        else:
            from perovsat_plugins.permanentMagnet import PermanentMagnet
            from perovsat_plugins.hysteresisRods import HysteresisRods
            if mode == "magnet":
                self.magnet = PermanentMagnet()
                self.magnet.magDipole_B = list(config.DIPOLE_BODY_AM2)
                self.magnet.magFieldInMsg.subscribeTo(self.message)
                self.sc.addDynamicEffector(self.magnet)
                self.sim.AddModelToTask("magneticTask", self.magnet)
            if mode in ("one", "eight"):
                for spec in config.RODS[:1] if mode == "one" else config.RODS:
                    rod = HysteresisRods()
                    rod.ModelTag = spec.tag
                    material = config.MATERIALS[spec.material]
                    rod.Bs, rod.Br, rod.Hc, rod.M0 = material.Bs, material.Br, material.Hc, material.M0
                    rod.V = np.pi*(config.ROD_DIAMETER_M/2)**2*config.ROD_LENGTH_M
                    rod.u_B = list(spec.axis)
                    rod.magFieldInMsg.subscribeTo(self.message)
                    self.sc.addStateEffector(rod)
                    self.sim.AddModelToTask("magneticTask", rod)
                    self.rods.append(rod)
        self.rec = self.sc.scStateOutMsg.recorder()
        self.sim.AddModelToTask("magneticTask", self.rec)
        self.sim.InitializeSimulation()
        self.run(0)

    def write_field(self, field):
        from Basilisk.architecture import messaging
        payload = messaging.MagneticFieldMsgPayload()
        payload.magField_N = list(field)
        self.message.write(payload)

    def run(self, until):
        self.sim.ConfigureStopTime(self.macros.sec2nano(until))
        self.sim.ExecuteSimulation()

    def state(self, rod):
        return self.sc.dynManager.getStateObject("hysteresisS_" + rod.ModelTag)

    def set_attitude(self, sigma):
        self.sc.dynManager.getStateObject("hubSigma").setState(np.asarray(sigma).reshape(3, 1).tolist())

    def rod_sample(self, rod, sigma=(0, 0, 0)):
        # Explicit evaluation avoids mistaking last-stage telemetry for accepted state.
        rod.computeDerivatives(0., [0., 0., 0.], [0., 0., 0.], list(sigma))
        rate = float(np.asarray(self.state(rod).getStateDeriv()).ravel()[0])
        rod.calcForceTorqueOnBody(0., [0., 0., 0.])
        return rate, np.asarray(self._rod_torque(rod)).reshape(3)

    def total_torque(self):
        total = np.zeros(3)
        if self.magnet is not None:
            self.magnet.computeForceTorque(0., 0.)
            total += np.asarray(self._magnet_torque(self.magnet)).reshape(3)
        for rod in self.rods:
            rod.calcForceTorqueOnBody(0., [0., 0., 0.])
            total += np.asarray(self._rod_torque(rod)).reshape(3)
        return total
