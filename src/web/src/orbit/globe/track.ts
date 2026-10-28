import type { Track, TrackPoint } from "../flightDynamicsApi";

const SIDEREAL_DAY_MS = 86_164_090.5;

/** A [longitude, latitude] pair, the order d3-geo takes. */
export type LonLat = [number, number];

/** The ground track as drawn: the past ends at the marker and the future starts there. */
export type SplitTrack = { past: LonLat[]; future: LonLat[] };

/** The orbit ring as drawn now, and where along it the fading trail starts. */
export type Ring = {
  points: { longitudeDeg: number; latitudeDeg: number; altitudeKm: number }[];
  trailStart: number;
};

/**
 * Split the track at the marker's time, joining both halves at the marker itself. The track is
 * fetched once a minute and the marker every second, so the split must follow the marker.
 */
export function splitTrack(
  points: readonly TrackPoint[],
  marker: { utcMs: number; longitudeDeg: number; latitudeDeg: number },
): SplitTrack {
  const here: LonLat = [marker.longitudeDeg, marker.latitudeDeg];
  const past: LonLat[] = [];
  const future: LonLat[] = [here];
  for (const point of points) {
    const lonLat: LonLat = [point.longitude_deg, point.latitude_deg];
    if (Date.parse(point.utc) <= marker.utcMs) past.push(lonLat);
    else future.push(lonLat);
  }
  past.push(here);
  return { past, future };
}

/**
 * The orbit ring at `nowMs`. It was computed with the Earth held still at the track's time, so
 * it is turned west by the Earth's rotation since, and the trail starts at the point for now.
 */
export function ringAt(track: Track, nowMs: number): Ring {
  const elapsedMs = nowMs - Date.parse(track.computed_for_utc);
  const earthTurnDeg = (360 * elapsedMs) / SIDEREAL_DAY_MS;
  const steps = track.orbit_path.length - 1;
  const stepsSince = Math.round(elapsedMs / (track.step_s * 1000));
  return {
    points: track.orbit_path.map((point) => ({
      longitudeDeg: point.longitude_deg - earthTurnDeg,
      latitudeDeg: point.latitude_deg,
      altitudeKm: point.altitude_km,
    })),
    trailStart: ((stepsSince % steps) + steps) % steps,
  };
}
