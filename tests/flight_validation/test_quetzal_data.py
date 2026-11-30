"""Data hygiene checks independent of downloads or a native simulation runtime."""
import unittest
try:
    import numpy as np
    import pandas as pd
except ModuleNotFoundError:
    AVAILABLE = False
else:
    from experiments.flight_validation.quetzal1.run import prepare, daily_summary, STEP
    AVAILABLE = True


@unittest.skipUnless(AVAILABLE, 'flight analysis requires numpy and pandas')
class FlightDataTests(unittest.TestCase):
    def row(self, **changes):
        row = dict(source_row=2, UTC_Timestamp='16:43:55 - 28/04/2020',
                   gyro_X=3., gyro_Y=4., gyro_Z=0., mag_X=20., mag_Y=10., mag_Z=30.,
                   ADCS_status=83, transmission_flags_ADCS=15)
        row.update(changes)
        return row

    def test_near_zero_magnetometer_preserves_gyro(self):
        d = prepare(pd.DataFrame([self.row(mag_X=0., mag_Y=0., mag_Z=0.)]))
        self.assertTrue(d.gyro_usable.iloc[0])
        self.assertTrue(d.mag_near_zero.iloc[0])
        self.assertFalse(d.mag_candidate.iloc[0])
        self.assertAlmostEqual(d.omega_norm_deg_s.iloc[0], 5.)

    def test_bad_communication_flags(self):
        for flags in [0, 14, -1, 256, 1.5, np.nan, np.inf]:
            with self.subTest(flags=flags):
                d = prepare(pd.DataFrame([self.row(transmission_flags_ADCS=flags)]))
                self.assertFalse(d.gyro_usable.iloc[0])

    def test_invalid_timestamp_and_predeployment(self):
        for stamp in ['invalid', '15:20:17 - 28/04/2020']:
            d = prepare(pd.DataFrame([self.row(UTC_Timestamp=stamp)]))
            self.assertFalse(d.gyro_usable.iloc[0])

    def test_duplicate_keeps_one_but_conflict_rejects_both(self):
        d = prepare(pd.DataFrame([self.row(), self.row(source_row=3)]))
        self.assertEqual(int(d.gyro_usable.sum()), 1)
        d = prepare(pd.DataFrame([self.row(), self.row(source_row=3, gyro_X=8.)]))
        self.assertTrue(d.conflicting_timestamp.all())
        self.assertFalse(d.gyro_usable.any())

    def test_nonfinite_and_rail_gyro(self):
        for rate in [np.nan, np.inf, 100., -100.]:
            d = prepare(pd.DataFrame([self.row(gyro_X=rate)]))
            self.assertFalse(d.gyro_usable.iloc[0])

    def test_energy_units_and_quantization_bounds(self):
        d = prepare(pd.DataFrame([self.row(gyro_X=180., gyro_Y=0., gyro_Z=0.)]))
        self.assertAlmostEqual(d.energy_proxy_J.iloc[0], .5*.001816*np.pi**2)
        self.assertLess(d.energy_quantization_lower_J.iloc[0], d.energy_proxy_J.iloc[0])
        self.assertGreater(d.energy_quantization_upper_J.iloc[0], d.energy_proxy_J.iloc[0])
        self.assertAlmostEqual((127*STEP-100), -STEP/2)

    def test_daily_boundary_and_empty_days(self):
        d = prepare(pd.DataFrame([self.row(), self.row(source_row=3, UTC_Timestamp='15:20:18 - 29/04/2020')]))
        daily = daily_summary(d)
        self.assertEqual(daily.received_rows.tolist(), [1, 1]+[0]*12)
        self.assertTrue(pd.isna(daily.gyro_X_median.iloc[2]))


if __name__ == '__main__':
    unittest.main()
