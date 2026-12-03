"""Six-face solar illumination and physical irradiance.

Pure NumPy. Recordings, the Vizard HUD, and a future Ossila solar-simulator
bridge all call this module so a face percent on screen is the same number
written to disk. Nothing here imports Basilisk.

Frames, matching Basilisk ``simpleSolarPanel``:

- ``r_bn_n`` and ``r_sun_n`` are positions in the same inertial frame, meters.
- ``sigma_bn`` is the modified Rodrigues parameter of body B relative to N.
- ``s_hat`` points from the spacecraft toward the Sun.
- ``shadow_factor`` is eclipse visibility: 0 in full shadow, 1 in full Sun.

Illumination of a face is ``shadow * max(0, n_hat · s_hat_B)``. Irradiance is
that fraction times the local solar flux

    SOLAR_FLUX_EARTH_W_M2 * (AU_M / |r_sun - r_sc|)^2

which is Basilisk's inverse-square law (``AU * 1000`` meters, ``SOLAR_FLUX_EARTH``).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Basilisk astroConstants.h / simpleSolarPanel. AU_M is the AU2M macro
# (149597870.693 km * 1000). SOLAR_FLUX_EARTH_W_M2 is the flux the validated
# SDK applies at that distance; simpleSolarPanel multiplies it by
# (AU_M / |r_sun - r_sc|)^2 * eclipse visibility * projected area.
SOLAR_FLUX_EARTH_W_M2 = 1372.5398
AU_M = 149_597_870_693.0

# Outward unit normals of the six bus faces, body frame.
FACE_NORMALS: dict[str, tuple[float, float, float]] = {
    "+X": (1.0, 0.0, 0.0),
    "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0),
    "-Y": (0.0, -1.0, 0.0),
    "+Z": (0.0, 0.0, 1.0),
    "-Z": (0.0, 0.0, -1.0),
}

# Below this, a face is fully in eclipse or fully edge-on / facing away.
_VISIBILITY_EPS = 1e-9

_FACE_ORDER = tuple(FACE_NORMALS)
_NORMALS = np.array([FACE_NORMALS[name] for name in _FACE_ORDER], dtype=np.float64)


@dataclass(frozen=True)
class FaceReading:
    """One face at one tick.

    ``illumination`` is in ``[0, 1]``: 1 means the face points straight at the
    Sun in full sunlight, at the spacecraft's current solar distance.
    ``irradiance_w_m2`` is ``flux_w_m2 * illumination``.
    ``state_label`` is ``"Eclipse"``, ``"Facing away / edge-on"``, or ``"Sunlit"``.
    """

    face: str
    illumination: float
    irradiance_w_m2: float
    state_label: str


def mrp_to_dcm(sigma_bn: np.ndarray) -> np.ndarray:
    """Direction-cosine matrix ``C_BN`` from an MRP (inertial N → body B).

    Schaub & Junkins, the same map as
    ``Basilisk.utilities.RigidBodyKinematics.MRP2C``::

        C = I + (8 [s×]^2 - 4 (1 - |s|^2) [s×]) / (1 + |s|^2)^2

    ``sigma_bn`` of shape ``(3,)`` returns ``(3, 3)``. A batch of shape
    ``(N, 3)`` returns ``(N, 3, 3)``.

    Sign check: ``sigma_bn = [0, tan(pi/8), 0]`` is +90 deg about +Y, and
    ``C_BN @ [1, 0, 0]`` is ``[0, 0, 1]`` (inertial +X lands on body +Z).
    """

    sigma = np.asarray(sigma_bn, dtype=np.float64)
    if sigma.shape == (3,):
        return _mrp_batch(sigma.reshape(1, 3))[0].copy()
    if sigma.ndim == 2 and sigma.shape[1] == 3:
        return _mrp_batch(sigma)
    raise ValueError(
        f"sigma_bn must have shape (3,) or (N, 3), got {tuple(sigma.shape)}"
    )


def compute_face_readings(
    r_bn_n: np.ndarray,
    sigma_bn: np.ndarray,
    r_sun_n: np.ndarray,
    shadow_factor: float,
) -> dict[str, FaceReading] | None:
    """Illumination of all six faces at one tick.

    Returns ``None`` when ``r_sun_n - r_bn_n`` is non-finite or has zero
    length, so a live display can show "unavailable" instead of a fake zero.
    ``shadow_factor`` and each face cosine are clamped to ``[0, 1]``.
    """

    r_bn = np.asarray(r_bn_n, dtype=np.float64)
    sigma = np.asarray(sigma_bn, dtype=np.float64)
    r_sun = np.asarray(r_sun_n, dtype=np.float64)
    distance = _distance(r_bn.reshape(1, 3), r_sun.reshape(1, 3))
    if not np.isfinite(distance[0]) or distance[0] <= 0.0:
        return None

    shadow = np.array([_clamp01(float(shadow_factor))], dtype=np.float64)
    cosine, flux = _cosine_and_flux(
        r_bn.reshape(1, 3),
        sigma.reshape(1, 3),
        r_sun.reshape(1, 3),
        distance,
    )
    visibility = float(shadow[0])
    readings: dict[str, FaceReading] = {}
    for index, name in enumerate(_FACE_ORDER):
        incidence = float(cosine[0, index])
        illumination = visibility * incidence
        readings[name] = FaceReading(
            face=name,
            illumination=illumination,
            irradiance_w_m2=float(flux[0]) * illumination,
            state_label=_state_label(visibility, incidence),
        )
    return readings


def compute_face_series(
    r_bn_n: np.ndarray,
    sigma_bn: np.ndarray,
    r_sun_n: np.ndarray,
    shadow_factor: np.ndarray,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Vectorized face illumination and irradiance for ``N`` samples.

    ``r_bn_n``, ``sigma_bn``, and ``r_sun_n`` are ``(N, 3)``; ``shadow_factor``
    is ``(N,)``. Returns ``(illumination_by_face, irradiance_w_m2_by_face)``,
    each mapping ``"+X"`` … ``"-Z"`` to a float64 array of shape ``(N,)``.

    Raises ``ValueError`` if the shapes disagree or any Sun-spacecraft
    distance is non-positive or non-finite. Cosines and shadow are clamped
    to ``[0, 1]``, same as :func:`compute_face_readings`.
    """

    r_bn = np.asarray(r_bn_n, dtype=np.float64)
    sigma = np.asarray(sigma_bn, dtype=np.float64)
    r_sun = np.asarray(r_sun_n, dtype=np.float64)
    shadow = np.asarray(shadow_factor, dtype=np.float64)
    n = r_bn.shape[0]
    distance = _distance(r_bn, r_sun)
    bad = ~np.isfinite(distance) | (distance <= 0.0)
    if np.any(bad):
        raise ValueError(
            "Sun-spacecraft distance must be finite and positive; "
            f"{int(np.count_nonzero(bad))} of {n} samples are not"
        )

    shadow = np.clip(shadow, 0.0, 1.0)
    cosine, flux = _cosine_and_flux(r_bn, sigma, r_sun, distance)
    illumination = shadow[:, None] * cosine
    irradiance = flux[:, None] * illumination

    illumination_by_face: dict[str, np.ndarray] = {}
    irradiance_by_face: dict[str, np.ndarray] = {}
    for index, name in enumerate(_FACE_ORDER):
        illumination_by_face[name] = np.array(illumination[:, index], dtype=np.float64, copy=True)
        irradiance_by_face[name] = np.array(irradiance[:, index], dtype=np.float64, copy=True)
    return illumination_by_face, irradiance_by_face


def _mrp_batch(sigma: np.ndarray) -> np.ndarray:
    """``C_BN`` for every row of ``sigma`` (shape ``(N, 3)`` → ``(N, 3, 3)``)."""

    # C = I + (8 [s×]^2 - 4 (1 - |s|^2) [s×]) / (1 + |s|^2)^2
    s_sq = np.sum(sigma * sigma, axis=1)
    skew = _skew(sigma)
    numer = 8.0 * (skew @ skew) - 4.0 * (1.0 - s_sq)[:, None, None] * skew
    denom = (1.0 + s_sq) ** 2
    return np.eye(3, dtype=np.float64) + numer / denom[:, None, None]


def _skew(vectors: np.ndarray) -> np.ndarray:
    """Skew-symmetric ``[v×]`` for each row of ``vectors`` (shape ``(N, 3)``)."""

    x = vectors[:, 0]
    y = vectors[:, 1]
    z = vectors[:, 2]
    skew = np.zeros((vectors.shape[0], 3, 3), dtype=np.float64)
    # [  0  -z   y]
    # [  z   0  -x]
    # [ -y   x   0]
    skew[:, 0, 1] = -z
    skew[:, 0, 2] = y
    skew[:, 1, 0] = z
    skew[:, 1, 2] = -x
    skew[:, 2, 0] = -y
    skew[:, 2, 1] = x
    return skew


def body_sun_direction(
    r_bn_n: np.ndarray,
    sigma_bn: np.ndarray,
    r_sun_n: np.ndarray,
) -> np.ndarray:
    """Unit vector from the spacecraft toward the Sun, in the body frame.

    ``r_bn_n``, ``sigma_bn``, and ``r_sun_n`` are ``(N, 3)``. Returns ``(N, 3)``.
    Raises ``ValueError`` when any Sun-spacecraft distance is non-positive or
    non-finite. The vector is not folded by eclipse: eclipse is a separate
    visibility, not a change in the Sun's direction.
    """

    r_bn = np.asarray(r_bn_n, dtype=np.float64)
    sigma = np.asarray(sigma_bn, dtype=np.float64)
    r_sun = np.asarray(r_sun_n, dtype=np.float64)
    distance = _distance(r_bn, r_sun)
    bad = ~np.isfinite(distance) | (distance <= 0.0)
    if np.any(bad):
        raise ValueError(
            "Sun-spacecraft distance must be finite and positive; "
            f"{int(np.count_nonzero(bad))} of {r_bn.shape[0]} samples are not"
        )
    s_hat_n = (r_sun - r_bn) / distance[:, None]
    return np.einsum("nij,nj->ni", mrp_to_dcm(sigma), s_hat_n)


def _cosine_and_flux(
    r_bn_n: np.ndarray,
    sigma_bn: np.ndarray,
    r_sun_n: np.ndarray,
    distance_m: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Clamped face cosines ``(N, 6)`` and solar flux ``(N,)``.

    Distances are already known to be finite and positive. Column order
    follows ``FACE_NORMALS``.
    """

    s_hat_b = body_sun_direction(r_bn_n, sigma_bn, r_sun_n)
    cosine = np.clip(s_hat_b @ _NORMALS.T, 0.0, 1.0)
    flux = SOLAR_FLUX_EARTH_W_M2 * (AU_M / distance_m) ** 2
    return cosine, flux


def _distance(r_bn_n: np.ndarray, r_sun_n: np.ndarray) -> np.ndarray:
    return np.linalg.norm(r_sun_n - r_bn_n, axis=1)


def _state_label(visibility: float, incidence: float) -> str:
    if visibility <= _VISIBILITY_EPS:
        return "Eclipse"
    if incidence <= _VISIBILITY_EPS:
        return "Facing away / edge-on"
    return "Sunlit"


def _clamp01(value: float) -> float:
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value
