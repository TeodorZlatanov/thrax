"""Vectors and attitude quaternions, shared by the attitude physics and the Onboard Software's ADCS.

A quaternion is (w, x, y, z), scalar first, of unit length. An attitude quaternion q takes a
vector's body components into the inertial frame's as q v q*, the Hamilton convention, so its
kinematics are q̇ = ½ q ⊗ (0, ω) with ω the body rate in the body frame. Plain tuples rather than
arrays: the attitude is integrated forty times a second, and three-component NumPy operations
cost more than they save at that size.
"""

import math

type Vec3 = tuple[float, float, float]
type Quaternion = tuple[float, float, float, float]

IDENTITY: Quaternion = (1.0, 0.0, 0.0, 0.0)
ZERO: Vec3 = (0.0, 0.0, 0.0)
X_AXIS: Vec3 = (1.0, 0.0, 0.0)
Z_AXIS: Vec3 = (0.0, 0.0, 1.0)


def add(a: Vec3, b: Vec3) -> Vec3:
    """Return a + b."""
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def subtract(a: Vec3, b: Vec3) -> Vec3:
    """Return a minus b."""
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def scale(a: Vec3, factor: float) -> Vec3:
    """Return a times `factor`."""
    return (a[0] * factor, a[1] * factor, a[2] * factor)


def multiply(a: Vec3, b: Vec3) -> Vec3:
    """Return a and b multiplied component by component, as a diagonal inertia times a rate."""
    return (a[0] * b[0], a[1] * b[1], a[2] * b[2])


def dot(a: Vec3, b: Vec3) -> float:
    """Return a · b."""
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec3, b: Vec3) -> Vec3:
    """Return the cross product a x b."""
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a: Vec3) -> float:
    """Return the length of a."""
    return math.sqrt(dot(a, a))


def unit(a: Vec3) -> Vec3:
    """Return a scaled to unit length; raises ZeroDivisionError for the zero vector."""
    return scale(a, 1 / norm(a))


def angle_between(a: Vec3, b: Vec3) -> float:
    """Return the angle between two non-zero vectors, in radians, exact near 0 and π."""
    return math.atan2(norm(cross(a, b)), dot(a, b))


def to_inertial(q: Quaternion, body: Vec3) -> Vec3:
    """Return a body vector's components in the inertial frame: q v q*."""
    w, u = q[0], (q[1], q[2], q[3])
    twice_cross = scale(cross(u, body), 2)
    return add(add(body, scale(twice_cross, w)), cross(u, twice_cross))


def to_body(q: Quaternion, inertial: Vec3) -> Vec3:
    """Return an inertial vector's components in the body frame: q* v q."""
    return to_inertial(conjugate(q), inertial)


def conjugate(q: Quaternion) -> Quaternion:
    """Return q*, the opposite rotation."""
    return (q[0], -q[1], -q[2], -q[3])


def normalized(q: Quaternion) -> Quaternion:
    """Return q scaled back to unit length, as integration lets it drift."""
    length = math.sqrt(q[0] ** 2 + q[1] ** 2 + q[2] ** 2 + q[3] ** 2)
    return (q[0] / length, q[1] / length, q[2] / length, q[3] / length)


def from_axes(x: Vec3, y: Vec3, z: Vec3) -> Quaternion:
    """Return the quaternion that turns the frame's axes onto the orthonormal axes x, y and z.

    By Shepperd's method, which divides by the largest of the four candidates, so it is exact at
    every angle. Its scalar part is never negative.
    """
    # The rotation matrix has x, y and z as its columns: m[row][column].
    m = ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))
    trace = m[0][0] + m[1][1] + m[2][2]
    largest = max(trace, m[0][0], m[1][1], m[2][2])
    if largest == trace:
        s = 2 * math.sqrt(1 + trace)
        q = (s / 4, (m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s)
    elif largest == m[0][0]:
        s = 2 * math.sqrt(1 + m[0][0] - m[1][1] - m[2][2])
        q = ((m[2][1] - m[1][2]) / s, s / 4, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s)
    elif largest == m[1][1]:
        s = 2 * math.sqrt(1 + m[1][1] - m[0][0] - m[2][2])
        q = ((m[0][2] - m[2][0]) / s, (m[0][1] + m[1][0]) / s, s / 4, (m[1][2] + m[2][1]) / s)
    else:
        s = 2 * math.sqrt(1 + m[2][2] - m[0][0] - m[1][1])
        q = ((m[1][0] - m[0][1]) / s, (m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, s / 4)
    return normalized(q if q[0] >= 0 else (-q[0], -q[1], -q[2], -q[3]))


def rotation_vector(q: Quaternion) -> Vec3:
    """Return the rotation q makes as its axis times its angle in radians, the short way round."""
    w, u = q[0], (q[1], q[2], q[3])
    if w < 0:
        w, u = -w, scale(u, -1)
    sine_half = norm(u)
    if sine_half < 1e-12:
        return scale(u, 2)
    return scale(u, 2 * math.atan2(sine_half, w) / sine_half)


def axis_angle(axis: Vec3, angle_rad: float) -> Quaternion:
    """Return the rotation by `angle_rad` about the unit vector `axis`."""
    half_sine = math.sin(angle_rad / 2)
    return (math.cos(angle_rad / 2), *scale(axis, half_sine))


def product(a: Quaternion, b: Quaternion) -> Quaternion:
    """Return a ⊗ b: b's rotation, then a's."""
    return (
        a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
        a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
        a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
        a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0],
    )
