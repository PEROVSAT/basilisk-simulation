# Quetzal-1 parameter and uncertainty inventory

Values are not a calibrated simulation configuration. Null means unavailable, not zero.

| Parameter | Value | Unit | Provenance status | Source locator | Uncertainty / limitation |
| --- | --- | --- | --- | --- | --- |
| Form factor | "1U" | - | reported hardware | paper p.1231 | not applicable |
| Mass | 1.04 | kg | design analysis input | paper p.1233 | flight mass and tolerance not established |
| Principal inertia used for energy proxy | [0.001816, 0.001882, 0.001621] | kg m^2 | reported physical parameters; converted from kg mm^2 | paper Table 2 p.1233 | measurement method, covariance and off-diagonal terms not established |
| Center of mass | [6.7e-05, -0.001577, 0.002509] | m | reported physical parameters | paper Table 2 p.1233 | reference origin and tolerance need confirmation |
| Permanent magnet moment magnitude | 0.7363 | A m^2 | ground measured | paper p.1234 | measurement uncertainty not reported |
| Permanent moment body vector | [0, 0, -0.7363] | A m^2 | derived from measured magnitude and reported north-pole direction | paper pp.1234-1235 | mounting tolerance and net spacecraft residual dipole unknown |
| Magnet part and grade | "K&J D84, N42" | - | reported hardware | paper p.1234 | flight part certificate not inspected |
| Magnet diameter and height | [0.0127, 0.00635] | m | reported hardware | paper p.1234 | manufacturing tolerances not supplied |
| Hysteresis rods | "2 HyMu-80 rods along body X and Y" | - | reported hardware | paper pp.1234-1235 | axis mounting tolerances unknown |
| Rod length and diameter | [0.095, 0.001] | m | reported hardware | paper p.1234 | manufacturing tolerances not supplied |
| Rod volume each | 7.461282552275758e-08 | m^3 | derived cylinder volume | pi*(diameter/2)^2*length | propagate dimensional tolerances when available |
| Rod Bs, Br, Hc, p, q0 | UNKNOWN | T,T,A/m,-,- | missing | not established in inspected Quetzal-1 sources | do not substitute CSSWE or PEROVSAT fitted values as measurements |
| Initial rod state | UNKNOWN | - | missing | no pre-deployment magnetization history | requires physically admissible ensemble |
| Rod plane to ADCS PCB distance | 0.0649 | m | reported layout | paper p.1236 | not the full magnet-to-rod displacement vectors |
| Full magnetic geometry and residual dipole | UNKNOWN | m,A m^2 | incomplete | paper Figure 4 gives qualitative placement | need dimensioned hardware layout and assembled field map |
| Deployment epoch | "2020-04-28T15:20:18Z" | UTC | official registration | UN A/AC.105/INF/440 annex | used as plotting origin; sensor-time latency remains unknown |
| Orbit inclination | 51.64 | deg | official registration | UN A/AC.105/INF/440 annex | not an epoch-tagged osculating state |
| Orbit period, apogee, perigee | [92.68, 410, 408] | min,km,km | official registration | UN A/AC.105/INF/440 annex | not sufficient for initial orbital phase; differs from archive first-row altitude |
| Archive ECI position and velocity | UNKNOWN | likely km and km/s | ground-derived, units inferred from magnitude | variable dictionary rows 6-8 and 12-14; telemetry values | TLE lineage, epoch conventions, time standard and ECI realization not specified |
| Archive ECEF position | UNKNOWN | likely m | ground-derived, units inferred from magnitude | variable dictionary rows 3-5; telemetry values | not the same position units as ECI; must confirm upstream processing |
| Rate telemetry resolution | 0.7844 | deg/s | paper reported; quantization verified separately from archive | paper p.1241 | underlying step 200/255; rounding and encoding affect zero offset |
| Nominal sampling/transmission period | 10 | s | reported operating cadence | paper p.1237; archive README | received sampling is irregular; verify per-row CDHS_CYCLE_TIME |
| Gyro-to-spacecraft frame transformation | UNKNOWN | rotation | not independently verified | archive axis labels and paper plots | verify PCB/IMU mounting before component-level dynamics replay |
| Initial attitude quaternion | UNKNOWN | - | missing | not a column in received archive | requires calibrated magnetic and Sun-vector reconstruction or ensemble |
| Payload disturbance times and impulses | UNKNOWN | UTC,N m s | partially observable | archive reset/configuration/current flags; paper pp.1238-1240 | counters do not identify precise carousel motion between contacts |
| Aerodynamic coefficient | 2.4 | - | design assumption | paper Table 2 p.1233 | attitude-dependent area and density model required |

[Alvarez et al. (2023), Quetzal-1 ADCS](https://jossonline.com/storage/2023/05/Final-Alvarez-Design-and-On-Orbit-Performance-of-the-Attitude-Determination-and-Passive-Control-System-for-the-Quetzal-1-CubeSat.pdf)

[Official deployment registration](https://documents.un.org/doc/undoc/gen/v20/063/88/pdf/v2006388.pdf)

[Telemetry and variable dictionary](https://github.com/Quetzal-1-CubeSat-Team/quetzal1-telemetry/tree/86b512f52cad6cba850f63cd46f4dbb03ded93c3/telemetry)
