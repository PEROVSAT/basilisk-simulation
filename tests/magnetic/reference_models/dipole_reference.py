"""SI dipole torque and passive inertial-to-body rotation, using NumPy only."""
import numpy as np


def body_dcm(sigma):
    # Convert MRP to axis/angle, then use Rodrigues; no Basilisk MRP2C formula.
    sigma = np.asarray(sigma, dtype=float).reshape(3)
    length = np.linalg.norm(sigma)
    if length == 0:
        return np.eye(3)
    x, y, z = sigma / length
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    angle = -4 * np.arctan(length)
    return np.eye(3) + np.sin(angle)*skew + (1-np.cos(angle))*(skew @ skew)


def torque(moment_body, field_inertial, sigma=(0, 0, 0)):
    return np.cross(moment_body, body_dcm(sigma) @ np.asarray(field_inertial))


def euler_acceleration(inertia, omega, applied_torque):
    inertia, omega = np.asarray(inertia), np.asarray(omega)
    return np.linalg.solve(inertia, applied_torque - np.cross(omega, inertia @ omega))
