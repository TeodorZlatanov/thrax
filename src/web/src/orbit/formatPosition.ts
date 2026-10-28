/** Format a latitude for the spacecraft card: `4.539° N`. */
export function formatLatitude(degrees: number): string {
  return `${Math.abs(degrees).toFixed(3)}° ${degrees < 0 ? "S" : "N"}`;
}

/** Format a longitude for the spacecraft card: `110.640° W`. */
export function formatLongitude(degrees: number): string {
  return `${Math.abs(degrees).toFixed(3)}° ${degrees < 0 ? "W" : "E"}`;
}

/** Format an altitude above the WGS-84 ellipsoid: `504.2 km`. */
export function formatAltitude(kilometres: number): string {
  return `${kilometres.toFixed(1)} km`;
}

/** Format an inertial speed: `7.612 km/s`. */
export function formatSpeed(kilometresPerSecond: number): string {
  return `${kilometresPerSecond.toFixed(3)} km/s`;
}
