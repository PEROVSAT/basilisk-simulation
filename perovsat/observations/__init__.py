"""Read-only observations shared by recordings, Vizard, and the HITL bridge.

Face illumination, payload sun angles, and IMU truth live here, in pure
Python and NumPy, so they can be checked on a laptop that does not have
Basilisk installed.
"""

from perovsat.observations.faces import (
    AU_M,
    FACE_NORMALS,
    SOLAR_FLUX_EARTH_W_M2,
    FaceReading,
    compute_face_readings,
    compute_face_series,
    mrp_to_dcm,
)
from perovsat.observations.imu import (
    RAD_S_PER_RPM,
    ImuSample,
    extract_imu_sample,
    extract_imu_series,
)

__all__ = [
    "AU_M",
    "FACE_NORMALS",
    "FaceReading",
    "ImuSample",
    "RAD_S_PER_RPM",
    "SOLAR_FLUX_EARTH_W_M2",
    "compute_face_readings",
    "compute_face_series",
    "extract_imu_sample",
    "extract_imu_series",
    "mrp_to_dcm",
]
