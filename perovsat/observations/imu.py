"""IMU truth taken from a Basilisk spacecraft-state sample.

Recordings and the HITL bridge both call this module, so a logged sample and
a frame on the wire start from the same numbers. The functions themselves are
plain Python and NumPy: pass the ``omega_BN_B`` and
``nonConservativeAccelpntB_B`` fields (or arrays already copied out of a
recorder). This file does not import Basilisk.

``omega_BN_B`` is the body angular rate ``ω_BN_B`` in rad/s.
``nonConservativeAccelpntB_B`` is non-gravitational specific force in the body
frame, in m/s². In free fall it sits near zero. On the initial tick Basilisk's
finite-difference acceleration is ``0/0`` and comes back as NaN; that sample
is reported as zero.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Multiply rpm by this to get rad/s. Logs print rpm; samples stay in rad/s.
RAD_S_PER_RPM = 2.0 * math.pi / 60.0


@dataclass(frozen=True)
class ImuSample:
    """One IMU truth sample, ready for a recorder row or a bridge frame.

    ``accel_m_s2`` is specific force in the body frame, not gravitational
    acceleration. ``gyro_rad_s`` is ``omega_BN_B``. ``temperature_c`` stays
    ``None`` unless a caller has a real temperature; Basilisk does not.
    """

    sim_time_ns: int
    accel_m_s2: tuple[float, float, float]
    gyro_rad_s: tuple[float, float, float]
    temperature_c: float | None = None


def extract_imu_sample(
    sc_state_payload,
    *,
    sim_time_ns: int,
    stepped: bool,
) -> ImuSample:
    """Read gyro and specific force off one spacecraft-state payload.

    ``stepped=False`` is tick 0, before Basilisk has differenced velocity.
    Specific force is then ``(0, 0, 0)`` instead of the NaN in
    ``nonConservativeAccelpntB_B``. After the first step (``stepped=True``)
    every component must be finite.

    Components become builtin ``float`` values. A ``float32`` input stays
    exactly representable (``float(np.float32(x))`` does not round it again).
    """

    gyro_arr = np.asarray(sc_state_payload.omega_BN_B, dtype=np.float64)
    if not np.isfinite(gyro_arr).all():
        raise ValueError(f"omega_BN_B must be finite, got {gyro_arr.tolist()}")
    gyro = (float(gyro_arr[0]), float(gyro_arr[1]), float(gyro_arr[2]))
    if stepped:
        accel_arr = np.asarray(sc_state_payload.nonConservativeAccelpntB_B, dtype=np.float64)
        if not np.isfinite(accel_arr).all():
            raise ValueError(f"nonConservativeAccelpntB_B must be finite, got {accel_arr.tolist()}")
        accel = (float(accel_arr[0]), float(accel_arr[1]), float(accel_arr[2]))
    else:
        # Touch the field so a payload missing it fails here, then drop the NaN.
        _ = sc_state_payload.nonConservativeAccelpntB_B
        accel = (0.0, 0.0, 0.0)
    return ImuSample(
        sim_time_ns=int(sim_time_ns),
        accel_m_s2=accel,
        gyro_rad_s=gyro,
    )


def extract_imu_series(
    omega_bn_b: np.ndarray,
    non_conservative_accel_b: np.ndarray,
    times_ns: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Stack recorder columns into ``(gyro_rad_s, accel_m_s2)``, each ``(N, 3)``.

    Rows whose ``times_ns`` is 0 are the tick-0 sample: their specific force
    is set to zero so the finite-difference NaN does not leak into a
    recording. Every gyro and accel value must be finite after that guard.
    Both returned arrays are float64 copies.
    """

    gyro = np.array(omega_bn_b, dtype=np.float64, copy=True)
    accel = np.array(non_conservative_accel_b, dtype=np.float64, copy=True)
    times = np.asarray(times_ns)

    # Tick 0: Basilisk reports NaN specific force before any step.
    accel[times == 0] = 0.0
    if not np.isfinite(gyro).all():
        raise ValueError("gyro rates must be finite")
    if not np.isfinite(accel).all():
        raise ValueError(
            "specific force must be finite after zeroing the t = 0 sample"
        )
    return gyro, accel
