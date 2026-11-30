"""Flatley-Henretty reference in B, not the production S ODE.

Burton/Starek/Rock AAS 12-169 equations 2, 4, 7-10. Integration is
fixed-step RK4 in applied H, split at every sampled reversal. A separately
derived exact monotone solution provides a check on integration and signs.
No state projection is used by either evolution method.
"""
from dataclasses import dataclass
import math
import numpy as np

MU0 = 1.25663706212e-6


@dataclass(frozen=True)
class Material:
    Bs: float = .75
    Br: float = .001
    Hc: float = 5.
    volume: float = math.pi * .001**2 * .095

    def __post_init__(self):
        if not all(math.isfinite(v) for v in (self.Bs, self.Br, self.Hc, self.volume)):
            raise ValueError("parameters must be finite")
        if not 0 < self.Br < self.Bs or self.Hc <= 0 or self.volume <= 0:
            raise ValueError("require 0 < Br < Bs, Hc > 0, volume > 0")

    @property
    def k(self):
        return math.tan(math.pi*self.Br/(2*self.Bs))/self.Hc

    def flux(self, S):
        return 2*self.Bs/np.pi*np.arctan(S)

    def state(self, B):
        if np.any(~np.isfinite(B)) or np.any(np.abs(B) >= self.Bs):
            raise ValueError("flux must be finite and strictly inside saturation")
        return np.tan(np.pi*np.asarray(B)/(2*self.Bs))

    def bounds(self, H):
        return self.flux(self.k*(H-self.Hc)), self.flux(self.k*(H+self.Hc))

    def slope(self, H, B, direction):
        # Distance from the OPPOSITE boundary at the same flux density.
        if direction == 0:
            return 0.
        angle = math.pi*B/(2*self.Bs)
        opposite_H = math.tan(angle)/self.k - math.copysign(self.Hc, direction)
        fraction = abs(H-opposite_H)/(2*self.Hc)
        return 2*self.Bs*self.k/math.pi * math.cos(angle)**2 * fraction**2

    def moment(self, H, B, axis):
        return (np.asarray(B)/MU0-H)*self.volume*np.asarray(axis)


def exact_step(material, H0, B0, H1):
    """Solve df/dx=(1-f²)/2, x=abs(delta H)/Hc, analytically.

    f is the fractional horizontal distance from the opposite boundary.
    This bounded tanh form avoids exponent overflow near saturation.
    """
    if not all(math.isfinite(v) for v in (H0, B0, H1)):
        raise ValueError("nonfinite trajectory")
    if H1 == H0:
        return B0
    d = math.copysign(1., H1-H0)
    f0 = (d*(H0-float(material.state(B0))/material.k)+material.Hc)/(2*material.Hc)
    lo, hi = material.bounds(H0)
    # Validate in B: inverse tan becomes ill-conditioned near saturation.
    # Roundoff in the inverse alone can otherwise reject a valid boundary.
    tolerance = 32*np.finfo(float).eps*material.Bs
    if not lo-tolerance <= B0 <= hi+tolerance:
        raise ValueError("initial state outside major-loop bounds")
    f0 = min(1., max(0., f0))
    t = math.tanh(abs(H1-H0)/(2*material.Hc))
    f = (f0+t)/(1+f0*t)
    return float(material.flux(material.k*(H1+d*material.Hc*(1-2*f))))


def trajectory(material, H, B0=0., method="exact", max_dH=.1):
    H = np.asarray(H, dtype=float)
    if H.ndim != 1 or len(H) == 0 or not np.isfinite(H).all():
        raise ValueError("H must be a nonempty finite vector")
    lo, hi = material.bounds(H[0])
    if not lo-1e-14 <= B0 <= hi+1e-14:
        raise ValueError("initial flux outside major-loop bounds")
    if max_dH <= 0 or method not in ("exact", "rk4"):
        raise ValueError("invalid integration method or step")
    B = np.empty_like(H)
    B[0] = B0
    for i in range(1, len(H)):
        if method == "exact":
            B[i] = exact_step(material, H[i-1], B[i-1], H[i])
            continue
        n = max(1, math.ceil(abs(H[i]-H[i-1])/max_dH))
        h = (H[i]-H[i-1])/n
        b, x = B[i-1], H[i-1]
        for _ in range(n):
            a = material.slope(x, b, h)
            c = material.slope(x+h/2, b+h*a/2, h)
            d = material.slope(x+h/2, b+h*c/2, h)
            e = material.slope(x+h, b+h*d, h)
            b += h*(a+2*c+2*d+e)/6
            x += h
        B[i] = b
    if not np.isfinite(B).all():
        raise FloatingPointError("nonfinite integration result")
    return B


def integral(y, x):
    return float(np.sum((np.asarray(y)[1:]+np.asarray(y)[:-1])/2*np.diff(x)))


def cycle_loss(material, H, B, closure_atol=1e-8):
    if abs(H[-1]-H[0]) > closure_atol or abs(B[-1]-B[0]) > closure_atol:
        raise ValueError("energy loss requires a closed cycle; do not silently close it")
    return material.volume*integral(H, B)
