"""PEROVSAT physical, orbit, and mission defaults.

Zero ``perovsat`` imports (stdlib ``math`` only) so this module can be read or
imported anywhere without circular dependencies.
"""

from __future__ import annotations

import math

# -- Vehicle (rigid hub) -----------------------------------------------------

MASS_KG = 1.2
INERTIA_KGM2: tuple[tuple[float, float, float], ...] = (
    (0.002, 0.0, 0.0),
    (0.0, 0.002, 0.0),
    (0.0, 0.0, 0.001),
)

# -- Insertion orbit (classical Keplerian elements) --------------------------

ORBIT_R_EARTH_KM = 6378.0
ORBIT_ALTITUDE_KM = 420.0
ORBIT_ECCENTRICITY = 0.0005
ORBIT_INCLINATION_DEG = 51.64
ORBIT_RAAN_DEG = 48.2
ORBIT_AOP_DEG = 347.8
ORBIT_TRUE_ANOMALY_DEG = 85.3

# -- Initial state -----------------------------------------------------------

EPOCH_UTC = "2026 JUN 21 12:00:00.0 (UTC)"
INITIAL_SIGMA_BN = (0.2, -0.1, 0.3)  # body-to-inertial MRP [-]
INITIAL_OMEGA_B_RAD_S = (0.05, 0.07, 0.02)  # body-frame angular rate [rad/s]

# -- Passive magnetic attitude control (PMAC) --------------------------------

MAGNET_DIPOLE_AM2 = (0.0, 0.0, 0.15)  # permanent magnet dipole in body [A*m^2]

ROD_LENGTH_M = 0.095
ROD_DIAMETER_M = 0.002

# As-installed Flatley-Henretty parameters: (Bs [T], Br [T], Hc [A/m], M0 [A/m])
HYST_MATERIAL_Z_PARAMS: tuple[float, float, float, float] = (0.75, 0.001, 5.0, 0.0)
HYST_MATERIAL_XY_PARAMS: tuple[float, float, float, float] = (0.75, 0.003, 15.0, 0.0)

_DIAGONAL = math.sqrt(0.5)

# (tag, body_unit_axis, material_key)
RODS: tuple[tuple[str, tuple[float, float, float], str], ...] = (
    ("HystRod_Z1", (0.0, 0.0, 1.0), "Z"),
    ("HystRod_Z2", (0.0, 0.0, 1.0), "Z"),
    ("HystRod_X1", (1.0, 0.0, 0.0), "XY"),
    ("HystRod_X2", (1.0, 0.0, 0.0), "XY"),
    ("HystRod_Y1", (0.0, 1.0, 0.0), "XY"),
    ("HystRod_Y2", (0.0, 1.0, 0.0), "XY"),
    ("HystRod_D1", (_DIAGONAL, _DIAGONAL, 0.0), "XY"),
    ("HystRod_D2", (_DIAGONAL, -_DIAGONAL, 0.0), "XY"),
)

# -- Power -------------------------------------------------------------------

BATTERY_CAPACITY_WH = 40.0
INITIAL_SOC = 0.8

# Solar panels: (name, body_outward_normal, area_m2, efficiency)
PANELS: tuple[tuple[str, tuple[float, float, float], float, float], ...] = (
    ("+X", (1.0, 0.0, 0.0), 0.008, 0.23),
    ("+Y", (0.0, 1.0, 0.0), 0.008, 0.23),
    ("-Y", (0.0, -1.0, 0.0), 0.008, 0.23),
)

# Electrical loads: (name, count, ((state_name, power_w, duty), ...))
DEVICES: tuple[tuple[str, int, tuple[tuple[str, float, float], ...]], ...] = (
    ("NSLBus", 1, (("active", 1.0, 1.0),)),
    ("OBC", 1, (("idle", 0.0175, 0.75), ("active", 0.200, 0.25))),
    ("IMU", 1, (("idle", 0.001, 0.9), ("active", 0.01, 0.1))),
    ("SunSensor", 2, (("idle", 0.002, 0.9), ("active", 0.04, 0.1))),
    ("AMU", 16, (("idle", 0.0, 0.9992), ("active", 0.5, 0.0007))),
)

# -- Time and pacing ---------------------------------------------------------

STEP_S = 0.5
DURATION_S = 3600.0
PACE_FACTOR = 1.0
PACE_MAX_LAG_S = 0.1
