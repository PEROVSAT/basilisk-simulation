import json
from pathlib import Path
import unittest
import numpy as np
from .native_harness import Rig, native_only
from .reference_models.dipole_reference import body_dcm, torque

CASES = json.loads((Path(__file__).parent/'fixtures/reference_field_cases.json').read_text())


class DipoleReferenceTests(unittest.TestCase):
    def test_hand_calculated_cases(self):
        for case in CASES:
            with self.subTest(case=case['name']):
                np.testing.assert_allclose(torque([0, 0, .15], case['field_T']), case['torque_Nm'], atol=1e-20)

    def test_rotation_convention(self):
        sigma = [0, 0, np.tan(np.pi/8)]
        np.testing.assert_allclose(body_dcm(sigma) @ [1, 0, 0], [0, -1, 0], atol=1e-15)
        C = body_dcm([.2, -.1, .3])
        np.testing.assert_allclose(C @ C.T, np.eye(3), atol=1e-15)


@native_only
class CompiledPermanentMagnetTests(unittest.TestCase):
    def test_cases_frames_scaling_and_orthogonality(self):
        rig = Rig('magnet')
        rng = np.random.default_rng(1945)
        fields = [c['field_T'] for c in CASES] + list(rng.normal(size=(30, 3))*30e-6)
        for sigma in ([0, 0, 0], [.2, -.1, .3], [0, 0, np.tan(np.pi/8)]):
            rig.set_attitude(sigma)
            C = body_dcm(sigma)
            for scale in (0., .1, 1., 3.):
                m = np.array([0, 0, .15])*scale
                rig.magnet.magDipole_B = m.tolist()
                for field in fields:
                    with self.subTest(sigma=sigma, scale=scale, field=field):
                        rig.write_field(field)
                        rig.magnet.UpdateState(0)
                        actual = rig.total_torque()
                        expected = torque(m, field, sigma)
                        np.testing.assert_allclose(actual, expected, rtol=2e-13, atol=1e-18)
                        self.assertLess(abs(actual @ m), 1e-18)
                        self.assertLess(abs(actual @ (C @ field)), 1e-18)
                        np.testing.assert_allclose(C.T @ actual, np.cross(C.T @ m, field), atol=1e-18)
