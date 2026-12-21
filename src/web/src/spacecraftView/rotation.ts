/** A vector in TEME or in the body, in whatever unit its owner says. */
export type Vec3 = readonly [number, number, number];

/** An attitude as Housekeeping gives it, (w, x, y, z): it turns body directions into TEME's. */
export type Quaternion = readonly [number, number, number, number];

/** The solar arrays' normal in the body, at the side of the imager. */
export const ARRAYS_AXIS: Vec3 = [0, 1, 0];
/** Where the imager looks, and the S-band patch beside it. */
export const IMAGER_AXIS: Vec3 = [0, 0, -1];

const DEGREES = 180 / Math.PI;

function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

/** `vector` scaled to length 1. */
export function unit(vector: Vec3): Vec3 {
  const length = Math.hypot(...vector);
  return [vector[0] / length, vector[1] / length, vector[2] / length];
}

/** The angle between two directions, exact near 0° and 180°. */
export function angleDeg(a: Vec3, b: Vec3): number {
  return Math.atan2(Math.hypot(...cross(a, b)), dot(a, b)) * DEGREES;
}

/** Where a direction in the body points in TEME. */
export function toInertial([w, x, y, z]: Quaternion, body: Vec3): Vec3 {
  const axis: Vec3 = [x, y, z];
  const [i, j, k] = cross(axis, body);
  const twice: Vec3 = [2 * i, 2 * j, 2 * k];
  const across = cross(axis, twice);
  return [
    body[0] + w * twice[0] + across[0],
    body[1] + w * twice[1] + across[1],
    body[2] + w * twice[2] + across[2],
  ];
}

/** Four numbers as an attitude: scaled to length 1, which rounding takes them off. */
export function attitudeFrom([w, x, y, z]: Quaternion): Quaternion {
  const length = Math.hypot(w, x, y, z);
  return [w / length, x / length, y / length, z / length];
}

/** The whole turn from one attitude to another, the short way round. */
export function turnDeg(from: Quaternion, to: Quaternion): number {
  const [w, x, y, z] = from;
  const [a, b, c, d] = to;
  // The parts of from* times to: its scalar is the half turn's cosine, its vector the sine.
  const cosine = w * a + x * b + y * c + z * d;
  const sine = Math.hypot(
    w * b - x * a - y * d + z * c,
    w * c + x * d - y * a - z * b,
    w * d - x * c + y * b - z * a,
  );
  return 2 * Math.atan2(sine, Math.abs(cosine)) * DEGREES;
}

/** The attitude `share` of the way from one to another, at a steady rate the short way round. */
export function between(from: Quaternion, to: Quaternion, share: number): Quaternion {
  const cosine = from.reduce((sum, component, index) => sum + component * to[index], 0);
  const sign = cosine < 0 ? -1 : 1;
  const angle = Math.acos(Math.min(1, Math.abs(cosine)));
  // Too close to divide by their sine, the two are as good as one.
  const [first, second] =
    angle < 1e-6
      ? [1 - share, share]
      : [
          Math.sin((1 - share) * angle) / Math.sin(angle),
          Math.sin(share * angle) / Math.sin(angle),
        ];
  const mix = (index: 0 | 1 | 2 | 3) => first * from[index] + sign * second * to[index];
  return attitudeFrom([mix(0), mix(1), mix(2), mix(3)]);
}
