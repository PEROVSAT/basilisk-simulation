# Independent magnetic subsystem verification

## Decision and execution status — 2026-11-16

**The mathematical reference passes its checks; the deployed magnetic subsystem
is not yet independently validated.** The host can execute Python/NumPy, but has
no Basilisk, Docker executable, or installed WSL distribution. The existing
`.venv` contains Linux binaries. Compiled-module, native RKF45, orbital and WMM
reference comparisons therefore remain **NOT RUN**. Hardware accuracy remains
**INCONCLUSIVE**. No material values or production dynamics were changed.

The [execution report](../experiments/magnetic_validation/output/report.md) and
[machine-readable results](../experiments/magnetic_validation/output/results.json)
record individual outcomes, tolerances, platform, command, revision and source
hashes. CSV histories are generated locally but ignored by Git. Checked-in plots
contain independent reference curves only.

Baseline revision: `3b133dd648e8a1a2c30d650e7028cc9052320d4b`, clean worktree before
this task. Existing suite: 59 tests, 24 PASS, 35 skipped because Basilisk is absent.
Final suite: 76 tests, 34 PASS, 42 skipped; no failures. The added magnetic suite
has 17 tests: 10 PASS and 7 native tests NOT RUN. A skipped test is not a pass.

## Baseline implementation audit

| Item | Existing behavior |
| --- | --- |
| Permanent magnet | Body-fixed `(0,0,0.15)` A m². `MRP2C` rotates inertial field into body coordinates at every stage. `torqueExternalPntB_B = m × B_body`; no mass contribution. |
| Rod geometry | Eight independent rods; 95 mm length, 2 mm diameter, volume 2.9845130209e-7 m³ each; L/D = 47.5. Two Z, two X, two Y, two XY diagonals. |
| Z material | Bs=0.75 T, Br=0.001 T, Hc=5 A/m, M0=0 A/m. |
| Other material | Bs=0.75 T, Br=0.003 T, Hc=15 A/m, M0=0 A/m. |
| Rod state | One dimensionless S state per unique ModelTag, registered in the spacecraft state manager. |
| Reset | k computed from material values. Bseed=mu0 M0, capped at ±0.999 Bs, converted to S. Applied H is assumed zero, not read to initialize M0. |
| Task order | Spacecraft, SPICE/WMM/eclipse, then magnetic effectors and recorders. Inertial field is cached by each scheduled effector update for subsequent integration. |
| Integrator | Adaptive RKF45 jointly evolves hub and rod states. Task periods are not RKF45 internal steps or error tolerances. |
| State effector torque | `updateContributions` adds torque to `backSubContr.vecRot`; `calcForceTorqueOnBody` sets body torque reporting. Euler tests are needed to establish that these two hooks do not double-count. |
| Existing verification | Configuration, telemetry, mission and short simulation tests; no independent magnetic torque/loop/energy oracle before this change. |

Exact implemented equations, using mu0=1.25663706212e-6 T m/A:

```text
k = tan(pi Br/(2 Bs))/Hc
B_body = C_BN B_N
H = u_body · B_body / mu0
Bdot_body = C_BN finite_difference(B_N) - omega_body × B_body
Hdot = u_body · Bdot_body / mu0
f = clamp((sign(Hdot)*(H-S/k)+Hc)/(2 Hc), 0, 1)
Sdot = k f² Hdot
B_rod = (2 Bs/pi) atan(S)
M = B_rod/mu0 - H
m_rod = M V u_body
tau_body = m_rod × B_body
```

The stage derivative reads raw S without modifying it. Torque locally clamps S
into `[k(H-Hc), k(H+Hc)]`; scheduled updates clamp the actual state. Debug H, S,
B and M are cached from the last derivative invocation. Torque telemetry is also
cached. Neither is guaranteed to be the accepted state paired with the newly
read field. The validation harness explicitly evaluates accepted-state torque
and reads the state manager; it does not treat cached debug channels as truth.

The inertial finite difference supplies a rate while the inertial field itself
is held constant inside the task interval. That rate is not the derivative of
the held field. Tightening RKF45 tolerance cannot remove this scheduling error.
Constant inertial field tests isolate body transport before orbital experiments.

## Independent references and criteria

The dipole reference uses NumPy cross products and an axis-angle Rodrigues
rotation. It does not call Basilisk's MRP transformation. Hand cases include
parallel, antiparallel, perpendicular, arbitrary, zero and reversed fields.
The 0.15 A m² +Z dipole in 30 µT +X gives **+4.5e-6 N m along +Y**.
Compiled tests add seeded random fields, three attitudes, zero and scaled
dipoles, orthogonality and inertial/body covariance. Acceptance is 2e-13 relative
plus 1e-18 N m absolute error, covering floating-point operations without
loosening comparisons near zero. Actual compiled errors are unavailable.

The hysteresis reference integrates flux B using the published boundary-slope
equation with fixed-step RK4 in H. It also independently solves the monotonic
segment equation analytically: with x=|delta H|/Hc and fractional boundary
distance f, `df/dx=(1-f²)/2`. Its tanh solution is bounded without per-step
projection. Reversal points split segments. This differs from production's
time integration of S. The source basis is equations 2, 4 and 7–14 of
[Burton, Starek and Rock, AAS 12-169](https://web.stanford.edu/group/arl/cgi-bin/drupal/sites/default/files/public/publications/burton_aas_12_169.pdf).
The original empirical model is described by
[Flatley and Henretty, NASA](https://ntrs.nasa.gov/citations/19950021380).

Reference checks cover boundary remanence/coercivity, shape factor, B↔S,
directional slopes, sign symmetry, constant fields, valid initial states,
major-strip membership, saturation, finite parameters and closed-cycle energy.
Across two materials and eight waveforms, maximum RK4/exact discrepancy was
**1.22e-10 T**, against a 2e-8 T experiment budget, using RK4 increments no
larger than 0.1 Hc. An earlier finer-step run reached 2.55e-13 T. Fast reference tests use
1e-11 T absolute plus 1e-8 relative tolerance. These are numerical budgets,
not estimates of physical uncertainty.

`native_controlled` drives the actual C++ derivatives and torque with synthetic
field messages, using a separate RK4 driver and imposing each requested stage
state explicitly. This tests constitutive equations and the finite-difference
field-rate path; it deliberately does not test production RKF45 scheduling.
It exports reference and native B, S and torque, with M error metrics. Its
2e-7 T criterion accommodates explicit driver truncation. Native state/torque
tests separately quantify projection and require no mutation during ordinary
derivative and torque calls. These paths have not executed on this host and
must be checked against the installed 2.10.2 bindings.

![Reference histories](../experiments/magnetic_validation/output/reference_histories.png)

## Energy, convergence and sensitivity results

Loss is evaluated with signed trapezoidal `V integral H dB`, never an absolute
value that could hide energy generation. A cycle must close in both H and B
before being labeled a cycle loss. Six cycles establish the periodic reference;
only the last is measured. Open paths are not interpreted as dissipated energy.

For a body-X rod rotating about +Z in a constant inertial +X field,
`H=30 cos(theta)` and `tau_z=MV(-mu0*30 sin(theta))`. Independently quadratured
mechanical work `integral tau_z dtheta` is negative and balances positive loop
loss. This is a prescribed-motion reference test, not free-spacecraft detumbling.

| Sampling period, s | Z-rod loss, J | Relative loss error vs 0.025 s | Work/loss imbalance |
| --- | --- | --- | --- |
| 1.0 | 2.752057566e-8 | 6.5718e-4 | 6.5828e-4 |
| 0.5 | 2.753415556e-8 | 1.6406e-4 | 1.6451e-4 |
| 0.25 | 2.753755239e-8 | 4.0711e-5 | 4.1125e-5 |
| 0.1 | 2.753850364e-8 | 6.1685e-6 | 6.5798e-6 |
| 0.025 | 2.753867351e-8 | reference | 4.1123e-7 |

The 0.1 s result meets the 1e-4 relative energy budget. Closure errors are below
4e-18 T. **This table is reference trajectory/quadrature convergence, not a
claim that Basilisk's task-period convergence passed.** Native experiments use
1.0, 0.5, 0.25 and 0.1 s, retain all eight rods' histories and compare torque,
magnetization and angular rates on common times. The angular-rate budget is
1e-4 rad/s, roughly 0.1% of the initial rate magnitude. A finest-grid comparison
alone is not proof of asymptotic convergence. Long-term settling time remains
unestablished. The optional orbital experiment compares one orbit's angular
rates; it does not yet provide an independent WMM-vector or multi-day
energy/detumbling validation.

At ±30 A/m the other-rod reference loss is 3.83508e-8 J/cycle. One-at-a-time
0.5×/1×/2× studies vary Bs, Br, Hc and V. Br and V strongly affect these losses;
Bs is weakly identifiable at this field amplitude. Hc affects minor loops
nonlinearly. Volume variation keeps effective parameters fixed and is not a
physical prediction for changing diameter, which also changes demagnetization.
These sweeps are not statistical confidence intervals.

![Parameter sensitivity](../experiments/magnetic_validation/output/sensitivity.png)

## Discrepancies, corrections and unresolved software questions

1. **Initialization mismatch (source-audit calculation, INCONCLUSIVE intent).**
   With Z parameters, M0=0 and axial field 30 µT, reset seeds S=0. Projection
   then gives M≈2979.84 A/m. The associated `V H delta B` is 2.68938e-8 J,
   comparable to a reference cycle's loss, but is an open-path initialization
   term, not proven artificial dissipation. A low-M state can lie outside the
   model's admissible strip. Define whether M0 means zero-field preparation or
   actual initial magnetization before changing behavior. The native projection
   test preserves and exposes the current behavior; it is not a physical pass.
2. **Projection and derivative mismatch.** For a state below the lower boundary
   on an increasing ramp, clamped Sdot=k Hdot moves parallel to that boundary;
   its offset does not automatically disappear. The production comment claiming
   self-correction was corrected. Dynamics were not changed. Measure accepted
   projection jumps and stage torque differences in native runs before choosing
   an event-consistent field/state method.
3. **Telemetry timing.** Cached debug and torque channels may describe different
   stage/field pairs. They cannot establish energy balance without time alignment.
   No telemetry behavior was changed without a compiled baseline.
4. **Invalid native parameters.** C++ Reset logs warnings and then divides by Hc
   and k; nonfinite parameters, zero Hc, invalid axes and direct native use are
   not comprehensively rejected. Python configuration checks cover normal setup,
   but are not a complete native safety boundary. `evaluateTorque` can return
   zero for nonfinite torque while its `valid` flag still only reflects M.
   Exceptional recovery also writes state inside a dynamics callback. These are
   audit findings requiring native failure/regression tests before correction.
5. **Reference test failure corrected.** At H=1e7 A/m, inverse-tangent recovery
   near saturation produced an apparent fractional-boundary error of about
   6.25e-7 despite valid B. The reference now validates bounds in B with a
   machine-roundoff tolerance before limiting recovered fractional distance.
   The saturation regression passes. This was a reference conditioning issue,
   not a discovered production error.

No production dynamics defect has been reproduced with compiled output here;
therefore no untested dynamics patch is claimed as a fix. Misleading assertions
that configured properties were calibrated were corrected in configuration
comments, module documentation and architecture/development notes.

## Physical defensibility

**Permanent moment 0.15 A m²: unverified design assumption.** No part number,
dimensions, grade, temperature range, magnetization direction or supplier
moment certificate was found in the inspected configuration/documentation.
For approximately uniform magnetization, `m=MV`; a first estimate for a hard
magnet is `m≈Br V/mu0`, subject to its load line and demagnetization. Hypothetical
Br=1.2 T would require V≈157 mm³ for 0.15 A m². This is a dimensional estimate,
not an identified PEROVSAT magnet. Obtain the actual dimensions, grade-specific
remanence and recoil curves, orientation, thermal history and tolerances, then
measure the moment in three axes. Far-field dipole fits do not establish near-field
coupling, as discussed by [K&J Magnetics](https://www.kjmagnetics.com/blog/magnetic-dipole-moment).

**Rod values: unverified effective parameters.** Bs≈0.75 T may be plausible as
a bulk-scale saturation value, but that does not validate the fitted
external-field response of these installed rods. The manufacturer's
[HyMu-80 description](https://www.carpentertechnology.com/alloy-finder/hymu-80)
identifies a high-permeability nickel-iron-molybdenum alloy; it is not an
installed PEROVSAT calibration. The fitted curve depends on geometry,
processing, stress, heat treatment, temperature and magnetic environment.

[Gerhardt's magnetic measurement chapter, Table 7.2](https://davidgerhardt.com/dissertation/7_Magnetic_Measurement.pdf)
reports fitted open-circuit HyMu-80 values Bs=0.3000 T, Br=6.0618e-4 T,
Hc=0.3381 A/m, contrasted with closed-circuit datasheet values. Its ±20 A/m
modeled loop areas differ by nearly two orders of magnitude. These belong to
that apparatus and rods; they are not replacement values for PEROVSAT.
[Gerhardt's earlier CubeSat design study](https://davidgerhardt.com/publications/Gerhardt_SSC10_PMAC.pdf)
uses 95 mm × 1 mm rods (L/D=95), unlike this repository's 2 mm diameter.
It explicitly treats estimated effective parameters as requiring measurement.

**Interactions: INCONCLUSIVE.** No rod centers, magnet position, separations,
mounting material or measured field map is configured. The model applies only
the environmental field to every rod and omits mutual/ permanent-magnet bias.
For scale, the point-dipole axial estimate `mu0 m/(2 pi r³)` for m=0.15 A m² is
240 µT at 5 cm and 30 µT at 10 cm. These are illustrative separations, not the
actual layout; near-magnet geometry invalidates the point approximation.
Negligible coupling cannot be assumed. System-level measurements in
[Gerhardt et al., volume magnetization testing](https://www.sciencedirect.com/science/article/abs/pii/S0094576516304660)
address rods near other magnetic components.

**Environmental field: NOT RUN.** Before comparing values, record the actual
Basilisk WMM coefficient header/hash and validity interval, use matching
decimal year and geodetic altitude, and transform NOAA north/east/down fields
through ECEF into the simulation inertial frame. The configured epoch is June
2026. [NOAA WMM2025](https://www.ncei.noaa.gov/products/world-magnetic-model)
provides official test vectors and coefficients for the 2025–2030 model interval.
The runtime data fetcher's file version has not been verified here.

## Reproduction and remaining acceptance gates

From the repository root with Python and NumPy:

```bash
python -m unittest discover -s tests -v
python -m experiments.magnetic_validation.run_validation --native
```

Install matplotlib for plots if it is absent. On the supported Linux/WSL Docker
workflow, build the plugins before running the same native checks:

```bash
make plugins
make test
make run SCRIPT=experiments/magnetic_validation/run_validation.py ARGS='--native'
# Optional, more expensive full-environment experiment:
make run SCRIPT=experiments/magnetic_validation/run_validation.py ARGS='--native --orbital'
```

The exact Python executable used on this Windows host was the bundled runtime:

```powershell
$python = 'C:/Users/abdul/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'
& $python -m unittest discover -s tests -v
$env:PYTHONPATH = 'G:/basilisk-simulation/.build/magnetic-deps;G:/basilisk-simulation'
& $python -m experiments.magnetic_validation.run_validation --native
```

Plot-only dependencies were installed locally with `pip install --target
.build/magnetic-deps matplotlib pyparsing contourpy cycler fonttools kiwisolver
--no-deps`; NumPy and remaining dependencies were already bundled. The numerical
reference itself requires only NumPy. Regenerate the Markdown report with
`python -m experiments.magnetic_validation.generate_report
experiments/magnetic_validation/output`.

Acceptance still requires: execute and debug the native harness; validate native
closed-cycle torque/energy and projection jumps; establish RKF45/task-period and
multi-day detumbling convergence; verify WMM against official vectors; define
initialization semantics; harden invalid native inputs with compiled regression
tests; measure the flight magnet; measure individual and installed rod B–H loops
at Earth-field amplitudes, multiple bias fields and temperatures; fit effective
parameters with uncertainty; and map the assembled spacecraft's magnetic field.
The framework and executable references are delivered, but these outstanding
gates prevent declaring the user's full physical/native acceptance criteria met.

## Flight telemetry benchmark

The [Quetzal-1 benchmark](../experiments/flight_validation/quetzal1/README.md)
provides pinned 1U flight telemetry, reproducible detumbling plots, quality flags,
and a sourced parameter/uncertainty inventory. Its
[qualification report](../experiments/flight_validation/quetzal1/output/report.md)
documents the observations and remaining replay prerequisites. This is a data
qualification milestone; no flight-matched simulation or predictive validation
has yet been completed.
