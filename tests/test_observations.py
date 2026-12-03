"""Host-side tests for face illumination and IMU truth. No Basilisk."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from perovsat.observations.faces import (
    AU_M,
    FACE_NORMALS,
    SOLAR_FLUX_EARTH_W_M2,
    compute_face_readings,
    compute_face_series,
    mrp_to_dcm,
)
from perovsat.observations.imu import (
    extract_imu_sample,
    extract_imu_series,
)


_YAW_90 = np.array([0.0, math.tan(math.pi / 8), 0.0])


class _State:
    def __init__(self, omega, accel):
        self.omega_BN_B = omega
        self.nonConservativeAccelpntB_B = accel


class FaceTests(unittest.TestCase):
    def test_mrp_to_dcm_identity_orthogonality_and_batch(self):
        identity = mrp_to_dcm(np.zeros(3))
        np.testing.assert_allclose(identity, np.eye(3), atol=1e-12)

        samples = np.array(
            [
                [0.0, 0.0, 0.0],
                _YAW_90,
                [0.2, -0.1, 0.3],
                [0.4, 0.2, -0.5],
            ]
        )
        batch = mrp_to_dcm(samples)
        self.assertEqual(batch.shape, (4, 3, 3))
        for index, sigma in enumerate(samples):
            single = mrp_to_dcm(sigma)
            np.testing.assert_allclose(batch[index], single, atol=1e-12)
            np.testing.assert_allclose(single.T @ single, np.eye(3), atol=1e-12)
            self.assertAlmostEqual(float(np.linalg.det(single)), 1.0, places=12)

        # +90 deg about +Y takes inertial +X onto body +Z.
        turned = mrp_to_dcm(_YAW_90)
        np.testing.assert_allclose(turned @ np.array([1.0, 0.0, 0.0]), [0.0, 0.0, 1.0], atol=1e-12)

        with self.assertRaises(ValueError):
            mrp_to_dcm(np.zeros(4))
        with self.assertRaises(ValueError):
            mrp_to_dcm(np.zeros((2, 4)))

    def test_direct_sun_at_one_au_and_dark_faces(self):
        self.assertEqual(SOLAR_FLUX_EARTH_W_M2, 1372.5398)
        readings = compute_face_readings(
            np.zeros(3), np.zeros(3), np.array([AU_M, 0.0, 0.0]), 1.0
        )
        self.assertIsNotNone(readings)
        assert readings is not None
        self.assertEqual(readings["+X"].illumination, 1.0)
        self.assertEqual(readings["+X"].irradiance_w_m2, 1372.5398)
        self.assertEqual(readings["+X"].state_label, "Sunlit")
        for face in ("-X", "+Y", "-Y", "+Z", "-Z"):
            self.assertEqual(readings[face].illumination, 0.0)
            self.assertEqual(readings[face].irradiance_w_m2, 0.0)
            self.assertEqual(readings[face].state_label, "Facing away / edge-on")

        # Sun along +Y: +X is edge-on and -Y faces away. Both produce no light.
        edge = compute_face_readings(
            np.zeros(3), np.zeros(3), np.array([0.0, AU_M, 0.0]), 1.0
        )
        assert edge is not None
        self.assertEqual(edge["+Y"].illumination, 1.0)
        self.assertEqual(edge["+Y"].state_label, "Sunlit")
        self.assertEqual(edge["+X"].illumination, 0.0)
        self.assertEqual(edge["-Y"].illumination, 0.0)
        self.assertEqual(edge["+X"].state_label, "Facing away / edge-on")
        self.assertEqual(edge["-Y"].state_label, "Facing away / edge-on")

    def test_eclipse_scales_irradiance_and_clamps_to_unit_interval(self):
        sun = np.array([AU_M, 0.0, 0.0])
        partial = compute_face_readings(np.zeros(3), np.zeros(3), sun, 0.5)
        assert partial is not None
        self.assertEqual(partial["+X"].illumination, 0.5)
        self.assertEqual(partial["+X"].irradiance_w_m2, 1372.5398 * 0.5)
        self.assertEqual(partial["+X"].state_label, "Sunlit")

        full = compute_face_readings(np.zeros(3), np.zeros(3), sun, 0.0)
        assert full is not None
        for reading in full.values():
            self.assertEqual(reading.illumination, 0.0)
            self.assertEqual(reading.irradiance_w_m2, 0.0)
            self.assertEqual(reading.state_label, "Eclipse")

        over = compute_face_readings(np.zeros(3), np.zeros(3), sun, 1.5)
        under = compute_face_readings(np.zeros(3), np.zeros(3), sun, -0.2)
        assert over is not None and under is not None
        self.assertEqual(over["+X"].illumination, 1.0)
        self.assertEqual(under["+X"].illumination, 0.0)
        self.assertEqual(under["+X"].state_label, "Eclipse")

    def test_flux_follows_the_inverse_square_law(self):
        readings = compute_face_readings(
            np.zeros(3), np.zeros(3), np.array([2.0 * AU_M, 0.0, 0.0]), 1.0
        )
        assert readings is not None
        self.assertEqual(readings["+X"].illumination, 1.0)
        self.assertEqual(readings["+X"].irradiance_w_m2, 1372.5398 / 4.0)
        self.assertEqual(readings["-X"].irradiance_w_m2, 0.0)

    def test_degenerate_sun_vector_is_unavailable_for_one_tick_and_an_error_for_a_series(self):
        origin = np.zeros(3)
        self.assertIsNone(compute_face_readings(origin, origin, origin, 1.0))
        self.assertIsNone(
            compute_face_readings(origin, origin, np.array([np.nan, 0.0, 0.0]), 1.0)
        )

        good = np.array([AU_M, 0.0, 0.0])
        with self.assertRaises(ValueError) as caught:
            compute_face_series(
                np.zeros((2, 3)),
                np.zeros((2, 3)),
                np.vstack([good, np.zeros(3)]),
                np.ones(2),
            )
        self.assertIn("finite and positive", str(caught.exception))
        self.assertIn("1 of 2", str(caught.exception))

    def test_series_matches_single_tick_readings(self):
        positions = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0e6, -2.0e6, 3.0e6],
                [0.0, 0.0, 0.0],
                [5.0e7, 0.0, 0.0],
            ]
        )
        attitudes = np.array([np.zeros(3), _YAW_90, np.zeros(3), [0.1, -0.2, 0.05]])
        suns = np.array(
            [
                [AU_M, 0.0, 0.0],
                [AU_M, 0.0, 0.0],
                [2.0 * AU_M, 0.0, 0.0],
                [0.0, AU_M, AU_M],
            ]
        )
        shadow = np.array([1.0, 0.5, 0.0, 0.25])
        illumination, irradiance = compute_face_series(positions, attitudes, suns, shadow)
        self.assertEqual(set(illumination), set(FACE_NORMALS))
        for values in (*illumination.values(), *irradiance.values()):
            self.assertEqual(values.shape, (4,))
            self.assertEqual(values.dtype, np.float64)

        for index in range(4):
            single = compute_face_readings(
                positions[index], attitudes[index], suns[index], float(shadow[index])
            )
            assert single is not None
            for face in FACE_NORMALS:
                self.assertAlmostEqual(
                    single[face].illumination, float(illumination[face][index]), places=9
                )
                self.assertAlmostEqual(
                    single[face].irradiance_w_m2, float(irradiance[face][index]), places=6
                )


class ImuTests(unittest.TestCase):
    def test_tick_zero_replaces_nan_specific_force_and_later_ticks_must_be_finite(self):
        nan_force = _State([0.1, -0.2, 0.3], [np.nan, np.nan, np.nan])
        sample = extract_imu_sample(nan_force, sim_time_ns=0, stepped=False)
        self.assertEqual(sample.accel_m_s2, (0.0, 0.0, 0.0))
        self.assertEqual(sample.gyro_rad_s, (0.1, -0.2, 0.3))
        self.assertIsNone(sample.temperature_c)
        self.assertTrue(all(isinstance(value, float) for value in sample.accel_m_s2))

        with self.assertRaises(ValueError):
            extract_imu_sample(nan_force, sim_time_ns=1, stepped=True)

        finite = _State(
            np.array([np.float32(0.1), 0.0, 0.0], dtype=np.float32),
            [1.5, -2.5, 3.5],
        )
        stepped = extract_imu_sample(finite, sim_time_ns=50, stepped=True)
        self.assertEqual(stepped.accel_m_s2, (1.5, -2.5, 3.5))
        self.assertEqual(stepped.gyro_rad_s[0], float(np.float32(0.1)))
        self.assertIsInstance(stepped.gyro_rad_s[0], float)

        class MissingForce:
            omega_BN_B = (0.0, 0.0, 0.0)

        with self.assertRaises(AttributeError):
            extract_imu_sample(MissingForce(), sim_time_ns=0, stepped=False)
        with self.assertRaises(ValueError):
            extract_imu_sample(
                _State([np.nan, 0.0, 0.0], [0.0, 0.0, 0.0]),
                sim_time_ns=0,
                stepped=False,
            )

    def test_extract_imu_series_zeros_tick_zero_and_rejects_later_nans(self):
        omega = np.array([[0.1, 0.2, 0.3], [0.4, 0.5, 0.6], [0.7, 0.8, 0.9]])
        accel = np.array(
            [
                [1.0, 2.0, 3.0],
                [np.nan, np.nan, np.nan],
                [4.0, 5.0, 6.0],
            ]
        )
        times = np.array([5, 0, 7])
        gyro, specific = extract_imu_series(omega, accel, times)
        np.testing.assert_allclose(gyro, omega)
        np.testing.assert_allclose(specific[0], [1.0, 2.0, 3.0])
        np.testing.assert_allclose(specific[1], [0.0, 0.0, 0.0])
        np.testing.assert_allclose(specific[2], [4.0, 5.0, 6.0])
        self.assertEqual(gyro.dtype, np.float64)
        self.assertEqual(specific.dtype, np.float64)
        specific[0, 0] = 99.0
        self.assertEqual(accel[0, 0], 1.0)

        later = np.array([[0.0, 0.0, 0.0], [np.nan, 1.0, 1.0]])
        with self.assertRaisesRegex(ValueError, "specific force must be finite"):
            extract_imu_series(omega[:2], later, np.array([1, 2]))
        with self.assertRaisesRegex(ValueError, "gyro rates must be finite"):
            extract_imu_series(
                np.array([[np.nan, 0.0, 0.0], [0.0, 0.0, 0.0]]),
                np.zeros((2, 3)),
                np.array([0, 1]),
            )


if __name__ == "__main__":
    unittest.main()
