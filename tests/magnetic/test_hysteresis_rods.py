import unittest
import numpy as np
from .native_harness import Rig, native_only
from .reference_models.hysteresis_reference import Material, MU0, trajectory, cycle_loss, integral


class HysteresisReferenceTests(unittest.TestCase):
    def test_config_matches_audited_fixture(self):
        import json
        from pathlib import Path
        from perovsat import config
        fixture = json.loads((Path(__file__).parent/'fixtures/material_parameters.json').read_text())
        for name in ('z', 'xy'):
            for key, value in fixture[name].items():
                self.assertEqual(getattr(config.MATERIALS[name], key), value)
        self.assertEqual(config.ROD_LENGTH_M, fixture['length_m'])
        self.assertEqual(config.ROD_DIAMETER_M, fixture['diameter_m'])
        self.assertEqual(list(config.DIPOLE_BODY_AM2), fixture['dipole_body_Am2'])

    def test_boundary_slope_and_direction(self):
        p = Material()
        lo, hi = p.bounds(0.)
        self.assertAlmostEqual(p.slope(0., hi, 1), 0., delta=1e-18)
        self.assertGreater(p.slope(0., lo, 1), 0.)
        self.assertAlmostEqual(p.slope(0., hi, -1), p.slope(0., lo, 1))
        eps = 1e-4
        derivative = (p.bounds(eps)[0]-p.bounds(-eps)[0])/(2*eps)
        self.assertAlmostEqual(p.slope(0., lo, 1), derivative, delta=1e-12)
        H = np.linspace(0, 50, 101)
        np.testing.assert_allclose(trajectory(p, -H), -trajectory(p, H), atol=1e-16)

    def test_shape_and_boundaries(self):
        for p in (Material(), Material(Br=.003, Hc=15)):
            np.testing.assert_allclose(p.bounds(0), [-p.Br, p.Br], atol=1e-16)
            self.assertAlmostEqual(p.bounds(p.Hc)[0], 0.)
            for S in (-100., -.01, 0., .01, 100.):
                self.assertAlmostEqual(float(p.state(p.flux(S))), S, places=10)

    def test_independent_B_integration_against_exact_solution(self):
        p = Material()
        H = np.concatenate([np.linspace(0, 80, 101), np.linspace(80, -50, 101),
                            np.linspace(-50, 10, 101), np.linspace(10, -5, 101)])
        B = trajectory(p, H, method='rk4')
        np.testing.assert_allclose(B, trajectory(p, H), rtol=1e-8, atol=1e-11)
        lo, hi = p.bounds(H)
        self.assertTrue(np.all((B >= lo-1e-10) & (B <= hi+1e-10)))

    def test_constant_fields_and_initial_states(self):
        p = Material()
        for H in (-30., 0., 30.):
            for B0 in (p.bounds(H)[0], p.flux(p.k*H), p.bounds(H)[1]):
                np.testing.assert_allclose(trajectory(p, np.full(20, H), B0), B0)

    def test_closed_cycle_energy_and_rotating_rod_work(self):
        p = Material()
        theta = np.linspace(0, 12*np.pi, 12001)
        H = 30*np.cos(theta)
        B = trajectory(p, H, float(p.flux(p.k*H[0])))
        H, B, theta = H[-2001:], B[-2001:], theta[-2001:]
        loss = cycle_loss(p, H, B)
        self.assertGreater(loss, 0.)
        self.assertLess(loss, 4*p.volume*p.Bs*p.Hc)
        # Inertial B along X, body rotates about +Z, rod along body X.
        # tau_z = M V (-mu0 Hmax sin(theta)); mechanical work is integral tau dtheta.
        tau = (B/MU0-H)*p.volume*(-MU0*30*np.sin(theta))
        work = integral(tau, theta)
        self.assertAlmostEqual(-work/loss, 1., delta=2e-5)

    def test_saturation_and_invalid_inputs(self):
        p = Material()
        B = trajectory(p, [0, 1e7, -1e7])
        self.assertTrue(np.all(np.abs(B[1:]) > .999*p.Bs))
        self.assertTrue(np.all(np.abs(B) < p.Bs))
        for kwargs in ({'Hc': 0}, {'Br': .75}, {'Bs': np.nan}, {'volume': -1}):
            with self.assertRaises(ValueError):
                Material(**kwargs)
        with self.assertRaises(ValueError):
            trajectory(p, [0, np.nan])
        with self.assertRaises(ValueError):
            cycle_loss(p, [0, 1], [0, .01])


@native_only
class CompiledHysteresisTests(unittest.TestCase):
    def test_derivative_moment_torque_and_no_stage_mutation(self):
        rig = Rig('one', field=(30e-6, 0, 0), omega=(0, .2, 0))
        rod = rig.rods[0]
        p = Material()
        # Z rod: H=0 and Hdot = +omega_y B_x / mu0.
        for B in (-p.Br, -.3*p.Br, 0., .3*p.Br, p.Br):
            S = float(p.state(B))
            rig.state(rod).setState([[S]])
            rate, actual = rig.rod_sample(rod)
            expected_Bdot = p.slope(0, B, 1)*(.2*30e-6/MU0)
            expected_Sdot = expected_Bdot*np.pi/(2*p.Bs)*(1+S*S)
            self.assertAlmostEqual(rate, expected_Sdot, delta=1e-13)
            np.testing.assert_allclose(actual, np.cross(p.moment(0, B, [0, 0, 1]), [30e-6, 0, 0]), atol=1e-18)
            self.assertEqual(float(np.asarray(rig.state(rod).getState()).ravel()[0]), S)

    def test_projection_is_explicit_and_quantified(self):
        rig = Rig('one', field=(30e-6, 0, 30e-6))
        rod, p = rig.rods[0], Material()
        rig.state(rod).setState([[0.]])
        rate, actual = rig.rod_sample(rod)
        self.assertEqual(float(np.asarray(rig.state(rod).getState()).ravel()[0]), 0.)
        H = 30e-6/MU0
        expected_B = p.bounds(H)[0]
        np.testing.assert_allclose(actual, np.cross(p.moment(H, expected_B, [0, 0, 1]), [30e-6, 0, 30e-6]), atol=1e-18)
        rod.UpdateState(0)
        self.assertAlmostEqual(float(np.asarray(rig.state(rod).getState()).ravel()[0]), float(p.state(expected_B)), delta=1e-14)

    def test_finite_difference_and_transport_sign(self):
        rig = Rig('one', field=(0, 0, 0))
        rod, p = rig.rods[0], Material()
        for direction in (-1, 1):
            rod.Reset(0)
            rig.write_field([0, 0, 0])
            rod.UpdateState(0)
            rig.write_field([0, 0, direction*MU0])
            rod.UpdateState(1_000_000_000)
            rig.state(rod).setState([[0.]])
            rate, _ = rig.rod_sample(rod)
            expected = p.slope(direction, 0., direction)*direction*np.pi/(2*p.Bs)
            self.assertAlmostEqual(rate, expected, delta=1e-13)
