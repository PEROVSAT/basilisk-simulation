# Magnetic validation execution results

Numerical verification does not validate material properties.

| Check | Status | Details |
| --- | --- | --- |
| tests.magnetic.test_hysteresis_rods.CompiledHysteresisTests.test_derivative_moment_torque_and_no_stage_mutation | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_hysteresis_rods.CompiledHysteresisTests.test_finite_difference_and_transport_sign | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_hysteresis_rods.CompiledHysteresisTests.test_projection_is_explicit_and_quantified | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_boundary_slope_and_direction | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_closed_cycle_energy_and_rotating_rod_work | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_config_matches_audited_fixture | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_constant_fields_and_initial_states | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_independent_B_integration_against_exact_solution | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_saturation_and_invalid_inputs | PASS | "unittest criterion met" |
| tests.magnetic.test_hysteresis_rods.HysteresisReferenceTests.test_shape_and_boundaries | PASS | "unittest criterion met" |
| tests.magnetic.test_magnetic_integration.MagneticIntegrationTests.test_components_add_once_and_follow_euler_equation | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_magnetic_integration.MagneticIntegrationTests.test_nonzero_rate_euler_transport | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_numerical_convergence.NativeConvergenceTests.test_constant_field_rates_converge | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_numerical_convergence.ReferenceConvergenceTests.test_loop_quadrature_converges | PASS | "unittest criterion met" |
| tests.magnetic.test_permanent_magnet.CompiledPermanentMagnetTests.test_cases_frames_scaling_and_orthogonality | NOT RUN | "NOT RUN: Basilisk runtime unavailable" |
| tests.magnetic.test_permanent_magnet.DipoleReferenceTests.test_hand_calculated_cases | PASS | "unittest criterion met" |
| tests.magnetic.test_permanent_magnet.DipoleReferenceTests.test_rotation_convention | PASS | "unittest criterion met" |
| magnetic unittest execution | PASS | {"run": 17, "skipped": 7, "failures": 0, "errors": 0, "note": "PASS here means executed tests passed; skips remain NOT RUN"} |
| z/constant_positive: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": 0.0} |
| z/constant_negative: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": 0.0} |
| z/zero: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": null} |
| z/increasing: B RK4 versus exact | PASS | {"max_absolute": 9.814198065338786e-16, "rms_absolute": 4.3240963378124735e-16, "max_normalized": 8.923556827228607e-14} |
| z/decreasing: B RK4 versus exact | PASS | {"max_absolute": 9.814198065338786e-16, "rms_absolute": 4.3240963378124735e-16, "max_normalized": 8.923556827228607e-14} |
| z/sinusoid: B RK4 versus exact | PASS | {"max_absolute": 1.2174949807000623e-10, "rms_absolute": 2.3088719037701408e-11, "max_normalized": 2.4334683289895425e-08} |
| z/minor: B RK4 versus exact | PASS | {"max_absolute": 7.21847061291303e-13, "rms_absolute": 1.7403328509651328e-13, "max_normalized": 1.03121658222792e-10} |
| z/saturation: B RK4 versus exact | PASS | {"max_absolute": 1.4790391134056335e-12, "rms_absolute": 2.200949159547022e-13, "max_normalized": 2.002481923648242e-12} |
| xy/constant_positive: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": 0.0} |
| xy/constant_negative: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": 0.0} |
| xy/zero: B RK4 versus exact | PASS | {"max_absolute": 0.0, "rms_absolute": 0.0, "max_normalized": null} |
| xy/increasing: B RK4 versus exact | PASS | {"max_absolute": 1.3877787807814457e-16, "rms_absolute": 8.486080562725068e-17, "max_normalized": 1.529764554823835e-14} |
| xy/decreasing: B RK4 versus exact | PASS | {"max_absolute": 1.3877787807814457e-16, "rms_absolute": 8.486080562725068e-17, "max_normalized": 1.529764554823835e-14} |
| xy/sinusoid: B RK4 versus exact | PASS | {"max_absolute": 4.031000359894232e-12, "rms_absolute": 2.353661071509579e-12, "max_normalized": 1.1458355875040527e-09} |
| xy/minor: B RK4 versus exact | PASS | {"max_absolute": 2.444398849998919e-14, "rms_absolute": 1.1216992933586471e-14, "max_normalized": 4.637010416868456e-12} |
| xy/saturation: B RK4 versus exact | PASS | {"max_absolute": 1.3073930826834612e-11, "rms_absolute": 1.933753149059916e-12, "max_normalized": 1.7700915127034003e-11} |
| reference cycle energy and sampling convergence | PASS | [{"dt_s": 1.0, "loss_J": 2.752057565969216e-08, "mechanical_work_J": -2.7538691816266438e-08, "closure_T": 8.673617379884035e-19, "work_balance_relative": 0.0006582768034467416, "loss_relative_to_0025s": 0.0006571795180315698}, {"dt_s": 0.5, "loss_J": 2.7534155564157854e-08, "mechanical_work_J": -2.7538685272776063e-08, "closure_T": 8.673617379884035e-19, "work_balance_relative": 0.00016451234931299909, "loss_relative_to_0025s": 0.00016405829126531213}, {"dt_s": 0.25, "loss_J": 2.753755239490598e-08, "mechanical_work_J": -2.7538684863956872e-08, "closure_T": 3.469446951953614e-18, "work_balance_relative": 4.112453549430159e-05, "loss_relative_to_0025s": 4.0710638130825316e-05}, {"dt_s": 0.1, "loss_J": 2.7538503640476604e-08, "mechanical_work_J": -2.7538684837402343e-08, "closure_T": 2.6020852139652106e-18, "work_balance_relative": 6.579766573522818e-06, "loss_relative_to_0025s": 6.168467092226848e-06}, {"dt_s": 0.025, "loss_J": 2.7538673511877926e-08, "mechanical_work_J": -2.7538684836706757e-08, "closure_T": 1.734723475976807e-18, "work_balance_relative": 4.112336356975158e-07, "loss_relative_to_0025s": 0.0}] |
| material sensitivity (not confidence intervals) | INCONCLUSIVE | [{"material": "z", "parameter": "Bs", "factor": 0.5, "loss_J": 2.7535911331631233e-08}, {"material": "z", "parameter": "Bs", "factor": 1.0, "loss_J": 2.7538503640476594e-08}, {"material": "z", "parameter": "Bs", "factor": 2.0, "loss_J": 2.7539151861667908e-08}, {"material": "z", "parameter": "Br", "factor": 0.5, "loss_J": 1.3769575930833954e-08}, {"material": "z", "parameter": "Br", "factor": 1.0, "loss_J": 2.7538503640476594e-08}, {"material": "z", "parameter": "Br", "factor": 2.0, "loss_J": 5.507182266326247e-08}, {"material": "z", "parameter": "Hc", "factor": 0.5, "loss_J": 3.1671303620888227e-08}, {"material": "z", "parameter": "Hc", "factor": 1.0, "loss_J": 2.7538503640476594e-08}, {"material": "z", "parameter": "Hc", "factor": 2.0, "loss_J": 1.943947865191167e-08}, {"material": "z", "parameter": "volume", "factor": 0.5, "loss_J": 1.3769251820238297e-08}, {"material": "z", "parameter": "volume", "factor": 1.0, "loss_J": 2.7538503640476594e-08}, {"material": "z", "parameter": "volume", "factor": 2.0, "loss_J": 5.507700728095319e-08}, {"material": "xy", "parameter": "Bs", "factor": 0.5, "loss_J": 3.8350851680466915e-08}, {"material": "xy", "parameter": "Bs", "factor": 1.0, "loss_J": 3.8350771580679354e-08}, {"material": "xy", "parameter": "Bs", "factor": 2.0, "loss_J": 3.8350751557296474e-08}, {"material": "xy", "parameter": "Br", "factor": 0.5, "loss_J": 1.9175375778648237e-08}, {"material": "xy", "parameter": "Br", "factor": 1.0, "loss_J": 3.8350771580679354e-08}, {"material": "xy", "parameter": "Br", "factor": 2.0, "loss_J": 7.670170336093383e-08}, {"material": "xy", "parameter": "Hc", "factor": 0.5, "loss_J": 7.025292378878637e-08}, {"material": "xy", "parameter": "Hc", "factor": 1.0, "loss_J": 3.8350771580679354e-08}, {"material": "xy", "parameter": "Hc", "factor": 2.0, "loss_J": 1.2498504187117614e-08}, {"material": "xy", "parameter": "volume", "factor": 0.5, "loss_J": 1.9175385790339677e-08}, {"material": "xy", "parameter": "volume", "factor": 1.0, "loss_J": 3.8350771580679354e-08}, {"material": "xy", "parameter": "volume", "factor": 2.0, "loss_J": 7.670154316135871e-08}] |
| initialization source-audit calculation at axial 30 uT | INCONCLUSIVE | {"requested_M0_Am": 0, "projected_M_Am": 2979.838242934596, "projection_VHdeltaB_J": 2.6893848108617987e-08, "explanation": "Reset assumes H=0; projection at nonzero H changes M0. This is an open-path energy term, not a cycle loss."} |
| compiled controlled histories and RKF45 convergence experiments | NOT RUN | "Basilisk unavailable" |
| orbital WMM convergence and detumbling | NOT RUN | "requires Basilisk and --orbital; long-term settling not established" |
| independent WMM reference-vector comparison | NOT RUN | "requires runtime coefficient identity, epoch, geodetic-to-ECEF and inertial rotation checks against NOAA test vectors" |
| hardware magnetic moment, rod calibration and coupling | INCONCLUSIVE | "No part number, B-H measurements, heat treatment, temperature or magnetic layout supplied" |
| plots | PASS | "reference_histories.png and sensitivity.png generated; reference curves only" |

## Provenance

```json
{
  "executed_at_utc": "2026-11-16T20:09:16.905244+00:00",
  "python": "3.12.14 (main, Aug 25 2026, 14:01:42) [MSC v.1944 64 bit (AMD64)]",
  "numpy": "2.3.5",
  "platform": "Windows-11-10.0.26200-SP0",
  "command": [
    "G:\\basilisk-simulation\\experiments\\magnetic_validation\\run_validation.py",
    "--native"
  ],
  "native_available": false,
  "git_revision": "3b133dd648e8a1a2c30d650e7028cc9052320d4b",
  "source_sha256": {
    "ExternalModules\\hysteresisRods\\hysteresisRods.cpp": "cddfc5c52a79ec749e7f7f074f1ffe73341bbbe8260b69b75b0bcd54357c18fe",
    "ExternalModules\\hysteresisRods\\hysteresisRods.h": "4ff5b1a98264766b812135ee3253f53bd616197c411739b63dae0edd3fadad28",
    "ExternalModules\\hysteresisRods\\hysteresisRods.i": "5cf8090ae99a08987ee0075e5658c340e22ba8b58b8dc4390e3c8b26a906f0fb",
    "ExternalModules\\hysteresisRods\\README.md": "661f9d5770e25d328817885fc8aa22a87488ce659db73e5facfc66c1f10584ca",
    "ExternalModules\\permanentMagnet\\permanentMagnet.cpp": "98643bda70a4c4e750d2aef600bd0f65751ed348cbf61135d07f832f11244758",
    "ExternalModules\\permanentMagnet\\permanentMagnet.h": "f7be871f482b220cab9de65fc780e0fc6de96c75e7d89f9fc33ae3c60bd8e9fa",
    "ExternalModules\\permanentMagnet\\permanentMagnet.i": "132cfc6840dc5b35f0a9359986f93f4ce9f14699b62c2e64d320292bc744783c",
    "perovsat\\config.py": "07f12b76ee90571ccd9d1f71ec99d980352ededf2ecfc2751a3e7c5cf939c472"
  }
}
```
