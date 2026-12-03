"""Host-side tests for payload sun-angle geometry. No Basilisk."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat import defaults
from perovsat.observations.faces import AU_M, mrp_to_dcm
from perovsat.observations.sun_angles import (
    PAYLOAD_FACES,
    OrbitSlice,
    PayloadOrbit,
    alignment_to_body_z_deg,
    argument_of_latitude_deg,
    beta_deg,
    build_payload_orbit,
    classify_detumble,
    design_orbit_period_s,
    dcm_to_mrp,
    extreme_orbit,
    face_incidence_deg,
    first_revolution,
    format_epoch,
    last_revolution,
    later_year_conditions,
    median_facing_over_spin_deg,
    mrp_aligning_body_z,
    near_nominal_fraction,
    nominal_orbit,
    parse_epoch,
    raan_rate_deg_s,
    roll_about_body_z,
    sample_fraction_below,
    sample_median_facing_deg,
    spin_average_incidence_deg,
    spin_fraction_below,
    transverse_envelope_deg,
)


def _orbit(beta: float, medians: dict[str, float], *, insertion: bool = False) -> PayloadOrbit:
    empty = np.array([np.nan])
    return PayloadOrbit(
        beta_deg=beta,
        day=beta,
        insertion=insertion,
        alignment_deg=2.0,
        latitude_deg=np.array([2.5]),
        eclipse=np.array([False]),
        curves={face: empty for face in PAYLOAD_FACES},
        best_deg=empty,
        worst_deg=empty,
        median_facing_deg=medians,
        fraction_below={face: (0.0, 0.0) for face in PAYLOAD_FACES},
        sunlit_incidence_deg={face: np.array([10.0, 40.0]) for face in PAYLOAD_FACES},
    )


class GeometryTests(unittest.TestCase):
    def test_dcm_to_mrp_roundtrips_the_short_rotation(self):
        samples = np.array(
            [
                [0.0, 0.0, 0.0],
                [0.0, math.tan(math.pi / 8.0), 0.0],
                [0.2, -0.1, 0.3],
                [-0.4, 0.2, 0.5],
            ]
        )
        for sigma in samples:
            recovered = dcm_to_mrp(mrp_to_dcm(sigma))
            np.testing.assert_allclose(recovered, sigma, atol=1e-10)

    def test_aligned_body_z_points_along_the_field_and_reports_the_roll(self):
        field = np.array([0.2, -0.4, 0.9])
        reference = np.array([0.0, 0.0, 1.0])
        roll = -0.7
        sigma = mrp_aligning_body_z(field, reference, roll)
        direction = mrp_to_dcm(sigma) @ (field / np.linalg.norm(field))
        np.testing.assert_allclose(direction, [0.0, 0.0, 1.0], atol=1e-10)
        measured = roll_about_body_z(sigma.reshape(1, 3), field.reshape(1, 3), reference.reshape(1, 3))
        self.assertAlmostEqual(float(measured[0]), roll, places=8)
        angle = alignment_to_body_z_deg(sigma.reshape(1, 3), field.reshape(1, 3))
        self.assertAlmostEqual(float(angle[0]), 0.0, places=8)

    def test_incidence_of_each_payload_face(self):
        sun = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, -1.0], [-1.0, 0.0, 0.0]])
        np.testing.assert_allclose(face_incidence_deg(sun, "+Z"), [0.0, 180.0, 90.0])
        np.testing.assert_allclose(face_incidence_deg(sun, "-X"), [90.0, 90.0, 0.0])

    def test_transverse_envelope_and_spin_average(self):
        sun = np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
        best, worst = transverse_envelope_deg(sun)
        np.testing.assert_allclose(best, [0.0, 90.0], atol=1e-8)
        np.testing.assert_allclose(worst, [180.0, 90.0], atol=1e-8)
        average = spin_average_incidence_deg(sun)
        np.testing.assert_allclose(average, [90.0, 90.0], atol=0.5)

    def test_spin_statistics_match_a_uniform_clock_angle(self):
        sun = np.array([[1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, 0.0, 1.0]])
        shadow = np.array([1.0, 1.0, 0.0, 0.0])
        self.assertAlmostEqual(median_facing_over_spin_deg(sun, shadow), 45.0, delta=0.5)
        # Two of four samples are sunlit and in the XY plane, so a quarter of
        # those clocks are inside 45° and none of the eclipse samples are.
        self.assertAlmostEqual(spin_fraction_below(sun, shadow, 45.0), 0.125, places=3)
        self.assertAlmostEqual(spin_fraction_below(sun[:1], np.array([1.0]), 60.0), 1.0 / 3.0, places=3)

    def test_sample_scores_ignore_eclipse_and_faces_looking_away(self):
        incidence = np.array([0.0, 10.0, 80.0, 100.0])
        shadow = np.array([0.0, 1.0, 1.0, 1.0])
        self.assertEqual(sample_median_facing_deg(incidence, shadow), 45.0)
        self.assertAlmostEqual(sample_fraction_below(incidence, shadow, 45.0), 0.25)
        self.assertAlmostEqual(sample_fraction_below(incidence, shadow, 60.0), 0.25)

    def test_argument_of_latitude_and_beta(self):
        radius = 7_000_000.0
        ascending = np.array([[radius, 0.0, 0.0]])
        descending = np.array([[-radius, 0.0, 0.0]])
        velocity = np.array([[0.0, 7_000.0, 4_000.0]])
        # Same orbit at the descending node is heading back south.
        descending_velocity = np.array([[0.0, -7_000.0, -4_000.0]])
        self.assertAlmostEqual(float(argument_of_latitude_deg(ascending, velocity)[0]), 0.0, places=6)
        self.assertAlmostEqual(
            float(argument_of_latitude_deg(descending, descending_velocity)[0]),
            180.0,
            places=6,
        )

        equatorial_velocity = np.array([[0.0, 7_500.0, 0.0]])
        overhead = ascending + np.array([[0.0, 0.0, AU_M]])
        opposite = ascending + np.array([[0.0, 0.0, -AU_M]])
        ahead = ascending + np.array([[0.0, AU_M, 0.0]])
        self.assertAlmostEqual(float(beta_deg(ascending, equatorial_velocity, overhead)[0]), 90.0, places=5)
        self.assertAlmostEqual(float(beta_deg(ascending, equatorial_velocity, opposite)[0]), -90.0, places=5)
        self.assertAlmostEqual(float(beta_deg(ascending, equatorial_velocity, ahead)[0]), 0.0, places=5)

    def test_revolution_slices_follow_argument_of_latitude(self):
        latitude = np.concatenate(
            [
                np.linspace(0.0, 360.0, 100, endpoint=False),
                np.linspace(0.0, 360.0, 100, endpoint=False),
            ]
        )
        opening = first_revolution(latitude)
        closing = last_revolution(latitude)
        self.assertLess(opening.stop, 120)
        self.assertGreater(closing.start, 80)
        self.assertEqual(closing.stop, latitude.size)


class StageAndRankingTests(unittest.TestCase):
    def test_classify_detumble_finds_tumble_capture_and_lock(self):
        t = np.arange(0.0, 1600.0)
        alignment = np.full(t.shape, 80.0)
        ramp = (t >= 500.0) & (t < 800.0)
        alignment[ramp] = 80.0 - (t[ramp] - 500.0) * (70.0 / 300.0)
        alignment[t >= 800.0] = 8.0
        stages = classify_detumble(t, alignment, period_s=100.0)
        self.assertGreater(stages.tumble.end_s, 500.0)
        self.assertLess(stages.tumble.end_s, 800.0)
        self.assertIsNotNone(stages.capture)
        self.assertIsNotNone(stages.locked)
        assert stages.locked is not None and stages.capture is not None
        self.assertGreater(stages.locked.start_s, 700.0)
        self.assertLess(stages.locked.start_s, 950.0)
        self.assertEqual(stages.capture.start_s, stages.tumble.end_s)
        self.assertEqual(stages.capture.end_s, stages.locked.start_s)
        self.assertGreater(stages.locked.end_s, t[-1])

    def test_never_locking_and_already_locked(self):
        t = np.arange(0.0, 400.0)
        wandering = classify_detumble(t, np.full(t.shape, 70.0), period_s=50.0)
        self.assertIsNone(wandering.locked)
        self.assertIsNone(wandering.capture)
        self.assertGreater(wandering.tumble.end_s, t[-1])

        locked = classify_detumble(t, np.full(t.shape, 5.0), period_s=50.0)
        self.assertIsNotNone(locked.locked)
        assert locked.locked is not None
        self.assertEqual(locked.locked.start_s, 0.0)
        self.assertEqual(locked.tumble.end_s, 0.0)
        self.assertIsNone(locked.capture)

    def test_nominal_is_the_median_beta_and_extremes_follow_one_face(self):
        orbits = [
            _orbit(-40.0, {"+Z": 70.0, "-X": 20.0}),
            _orbit(-10.0, {"+Z": 50.0, "-X": 40.0}),
            _orbit(5.0, {"+Z": 30.0, "-X": 55.0}, insertion=True),
            _orbit(30.0, {"+Z": 20.0, "-X": 60.0}),
            _orbit(70.0, {"+Z": 15.0, "-X": 80.0}),
        ]
        self.assertEqual(nominal_orbit(orbits).beta_deg, 5.0)
        self.assertEqual(extreme_orbit(orbits, "+Z", lowest=True).beta_deg, 70.0)
        self.assertEqual(extreme_orbit(orbits, "+Z", lowest=False).beta_deg, -40.0)
        self.assertEqual(extreme_orbit(orbits, "-X", lowest=True).beta_deg, -40.0)
        dark = _orbit(0.0, {"+Z": float("nan"), "-X": 10.0})
        self.assertTrue(math.isnan(extreme_orbit([*orbits, dark], "+Z", lowest=False).median_facing_deg["+Z"]))
        share = near_nominal_fraction(orbits, "+Z", nominal_orbit(orbits))
        # Nominal median is 30°. 30° and 20° are within 10°; the others are not.
        self.assertEqual(share, 2.0 / 5.0)

    def test_epoch_and_precession_samples(self):
        parsed = parse_epoch(defaults.EPOCH_UTC)
        self.assertEqual(format_epoch(parsed), defaults.EPOCH_UTC)
        rate_per_day = raan_rate_deg_s() * 86400.0
        self.assertLess(rate_per_day, 0.0)
        self.assertGreater(abs(rate_per_day), 4.0)
        self.assertLess(abs(rate_per_day), 6.0)
        self.assertGreater(design_orbit_period_s(), 5400.0)
        self.assertLess(design_orbit_period_s(), 5700.0)
        samples = later_year_conditions(24)
        self.assertEqual(len(samples), 24)
        days = [sample.day for sample in samples]
        self.assertEqual(days, sorted(days))
        self.assertGreater(days[0], 0.0)
        self.assertGreater(days[-1], 360.0)
        self.assertFalse(all(sample.raan_deg == samples[0].raan_deg for sample in samples))

    def test_build_payload_orbit_bins_a_face_on_pass(self):
        count = 72
        latitude = np.linspace(0.0, 360.0, count, endpoint=False)
        shadow = np.ones(count)
        shadow[(latitude > 80.0) & (latitude < 120.0)] = 0.0
        sun = np.zeros((count, 3))
        sun[:, 2] = 1.0
        sun[:, 0] = 0.0
        incidence = {face: face_incidence_deg(sun, face) for face in PAYLOAD_FACES}
        geom = OrbitSlice(
            beta_deg=10.0,
            alignment_deg=1.0,
            latitude_deg=latitude,
            shadow=shadow,
            sun_body=sun,
            incidence_deg=incidence,
        )
        orbit = build_payload_orbit(geom, day=3.0, insertion=False, spans_orbit=False)
        self.assertEqual(orbit.latitude_deg.size, 72)
        self.assertAlmostEqual(float(np.nanmedian(orbit.curves["+Z"])), 0.0, places=6)
        self.assertAlmostEqual(float(np.nanmedian(orbit.curves["-X"])), 90.0, places=6)
        self.assertGreater(int(np.count_nonzero(orbit.eclipse)), 0)
        self.assertAlmostEqual(orbit.median_facing_deg["+Z"], 0.0, places=6)


if __name__ == "__main__":
    unittest.main()
