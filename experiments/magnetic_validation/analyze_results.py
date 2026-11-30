"""Metrics avoid relative errors at zero and reject nonfinite histories."""
import numpy as np


def errors(actual, reference):
    actual, reference = np.asarray(actual), np.asarray(reference)
    if actual.shape != reference.shape or not np.isfinite(actual).all() or not np.isfinite(reference).all():
        raise ValueError('mismatched or nonfinite histories')
    delta = actual-reference
    scale = float(np.max(np.abs(reference)))
    return {'max_absolute': float(np.max(np.abs(delta))),
            'rms_absolute': float(np.sqrt(np.mean(delta**2))),
            'max_normalized': float(np.max(np.abs(delta))/scale) if scale else None}
