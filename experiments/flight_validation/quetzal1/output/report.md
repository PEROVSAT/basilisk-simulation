# Quetzal-1 flight data qualification

**Milestone: telemetry qualification and benchmark inputs. No flight-matched simulation has been run.**

The pinned archive has 75,994 rows from 2020-04-28T16:43:55+00:00 to 2020-11-21T20:20:37+00:00. The first 14 deployment days contain 2,840 rows, including 2,840 usable gyro records.

First reception is 83.62 minutes after the registered deployment. The largest early gap is 24.69 hours, from 2020-04-30T04:15:33+00:00 to 2020-05-01T04:56:47+00:00.

Near-zero magnetic vectors occur in 1,630 early records (57.4%). These are separately flagged, not removed from the gyro analysis. All early ADCS communication flags report success. The 1 µT threshold is a diagnostic screen on uncalibrated measurements; other records are candidates, not certified valid Earth-field vectors.

All gyro values fit a 0.784313725 deg/s grid to the archive's four-decimal rounding tolerance. Zero is between code levels. No zero-offset correction or interpolation is applied. The published firmware truncates its byte conversion; do not interpret ±half a code as a complete measurement uncertainty.

![Early rates](detumbling_first14days.png)

| Deployment interval | Records | Median speed (deg/s) | X range | Y range | Z range |
| --- | ---: | ---: | --- | --- | --- |
| first_day | 205 | 19.3195 | -23.9216 to 19.2157 | -23.1373 to 21.5686 | -20.0000 to 17.6471 |
| day_6_to_7 | 110 | 3.5727 | -2.7451 to 1.1765 | -3.5294 to 1.1765 | 2.7451 to 3.5294 |
| second_week | 1136 | 4.0565 | -2.7451 to 1.1765 | -2.7451 to 0.3922 | 2.7451 to 4.3137 |

Statistics describe received samples, not uniform-time averages or continuously observed bounds.

![Coverage](coverage_and_quality.png)

![Energy proxy](rate_and_energy.png)

## What is established

- The archive captures the early high-rate phase and subsequent lower-rate rotation. The broad detumbling trend is reproduced directly from received telemetry.
- There are no duplicate UTC timestamps or exact duplicate records in this revision. Original Excel row IDs remain in the extracted and flagged CSV files.
- A complete state history cannot be recovered by filling contact gaps. Threshold crossing and settling times require interval bounds and a defined observation policy.
- The reported late Y-axis sign/range in the paper does not directly match this archive: retain the supplied axes and investigate the frame/plot convention instead of flipping Y to force agreement.
- Positions are ground-derived. Their numerical magnitudes imply ECEF metres and ECI kilometres (norm ratio approximately 1000); the dictionary leaves those units unspecified.

## Gates before a predictive replay

1. Confirm gyro-to-body mapping, onboard sample latency and UTC semantics. The received UTC column is not a demonstrated sensor acquisition timestamp.
2. Establish initial attitude from calibrated magnetic/Sun vectors where possible. Early near-zero magnetic records cannot constrain attitude.
3. Obtain effective installed-rod B-H parameters, initial magnetic-state bounds and dimensioned coupling geometry. Leave them unknown; do not borrow PEROVSAT values.
4. Confirm historical orbit provenance, units and inertial-frame definition; obtain a contemporaneous TLE or equivalent state with traceable epoch.
5. Treat reset-counter changes as intervals containing possible disturbances. PLD_ENABLE=0 does not prove absence of reset-triggered carousel motion.
6. Run native module/convergence verification, then an untuned uncertainty ensemble and held-out comparison. A successful data plot alone does not validate the magnetic model.

See [parameter inventory](../PARAMETERS.md), [source manifest](../sources.json), and [reproduction instructions](../README.md).

Derived telemetry tables and plots: CC BY-SA 4.0, attributed to the Quetzal-1 CubeSat Team and Universidad del Valle de Guatemala. Changes: timestamp parsing, quality flags, sampling summaries, derived rate/energy proxies and plots. No source measurements were overwritten.
