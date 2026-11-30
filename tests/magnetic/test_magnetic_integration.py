import unittest
import numpy as np
from perovsat import config
from .native_harness import Rig, native_only
from .reference_models.dipole_reference import torque, euler_acceleration
from .reference_models.hysteresis_reference import Material, MU0


@native_only
class MagneticIntegrationTests(unittest.TestCase):
    def test_components_add_once_and_follow_euler_equation(self):
        field = np.array([30e-6, -20e-6, 15e-6])
        for mode in ('none', 'magnet', 'one', 'eight', 'all'):
            with self.subTest(mode=mode):
                dt = .0001
                rig = Rig(mode, dt=dt, field=field)
                expected = np.zeros(3)
                if mode in ('magnet', 'all'):
                    expected += torque(config.DIPOLE_BODY_AM2, field)
                specs = config.RODS[:1] if mode == 'one' else config.RODS
                if mode in ('one', 'eight', 'all'):
                    self.assertEqual(len(rig.rods), len(specs))
                    for spec in specs:
                        mat = config.MATERIALS[spec.material]
                        p = Material(mat.Bs, mat.Br, mat.Hc)
                        H = field @ spec.axis / MU0
                        lo, hi = p.bounds(H)
                        B = np.clip(0., lo, hi)  # Documented current reset + projection.
                        expected += np.cross(p.moment(H, B, spec.axis), field)
                np.testing.assert_allclose(rig.total_torque(), expected, atol=1e-17)
                rig.run(dt)
                acceleration = np.asarray(rig.rec.omega_BN_B)[-1]/dt
                np.testing.assert_allclose(acceleration, euler_acceleration(config.INERTIA_KGM2, [0, 0, 0], expected), rtol=2e-5, atol=1e-10)

    def test_nonzero_rate_euler_transport(self):
        omega = np.array([.05, .07, .02])
        rig = Rig('magnet', dt=1e-5, omega=omega)
        expected = euler_acceleration(config.INERTIA_KGM2, omega, rig.total_torque())
        rig.run(1e-5)
        actual = (np.asarray(rig.rec.omega_BN_B)[-1]-omega)/1e-5
        np.testing.assert_allclose(actual, expected, rtol=2e-5, atol=1e-9)
