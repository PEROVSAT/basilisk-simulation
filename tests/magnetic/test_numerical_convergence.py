import unittest
import numpy as np
from .native_harness import Rig, native_only
from .reference_models.hysteresis_reference import Material, trajectory, cycle_loss


class ReferenceConvergenceTests(unittest.TestCase):
    def test_loop_quadrature_converges(self):
        p = Material()
        losses = []
        for dt in (1., .5, .25, .1, .025):
            t = np.arange(round(600/dt)+1)*dt
            H = 30*np.sin(2*np.pi*t/100)
            B = trajectory(p, H)
            n = round(100/dt)+1
            losses.append(cycle_loss(p, H[-n:], B[-n:]))
        errors = np.abs(np.array(losses[:-1])-losses[-1])
        self.assertTrue(np.all(np.diff(errors) < 0), (losses, errors))
        self.assertLess(errors[-1]/losses[-1], 1e-4)


@native_only
class NativeConvergenceTests(unittest.TestCase):
    def test_constant_field_rates_converge(self):
        histories = []
        for dt in (1., .5, .25, .1):
            rig = Rig('all', dt=dt, omega=(.05, .07, .02))
            rig.run(100.)
            histories.append(np.asarray(rig.rec.omega_BN_B)[-1])
        # Engineering numerical budget, not a hardware accuracy claim.
        errors = [np.linalg.norm(v-histories[-1]) for v in histories[:-1]]
        self.assertLess(errors[-1], 1e-4)
        self.assertLessEqual(errors[-1], errors[0]+1e-10)
