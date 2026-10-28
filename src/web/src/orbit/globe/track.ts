import type { EclipseSummary } from "../../eclipses/eclipsesApi";
import type { Track, TrackPoint } from "../flightDynamicsApi";

const SIDEREAL_DAY_MS = 86_164_090.5;

/** A [longitude, latitude] pair, the order d3-geo takes. */
export type LonLat = [number, number];

/** One stretch of ground track drawn the same way: dashed when the spacecraft is in eclipse. */
export type TrackRun = { points: LonLat[]; inEclipse: boolean };

/** The ground track as drawn: the past ends at the marker and the future starts there. */
export type SplitTrack = { past: TrackRun[]; future: TrackRun[] };

/** The orbit ring as drawn now, and where along it the fading trail starts. */
export type Ring = {
  points: { longitudeDeg: number; latitudeDeg: number; altitudeKm: number }[];
  trailStart: number;
};

type TimedPoint = { ms: number; lonLat: LonLat };

/** The point a fraction of the way from `a` to `b`, going the short way round in longitude. */
function between(a: LonLat, b: LonLat, fraction: number): LonLat {
  const eastward = ((b[0] - a[0] + 540) % 360) - 180;
  return [a[0] + eastward * fraction, a[1] + (b[1] - a[1]) * fraction];
}

/** The track's point at `ms`, between the two samples either side of it. */
function pointAt(points: readonly TimedPoint[], ms: number): LonLat {
  const after = points.findIndex((point) => point.ms >= ms);
  if (after <= 0) return points[Math.max(after, 0)].lonLat;
  const before = points[after - 1];
  const fraction = (ms - before.ms) / (points[after].ms - before.ms);
  return between(before.lonLat, points[after].lonLat, fraction);
}

/**
 * Split the track at the marker's time, joining both halves at the marker itself, and cut each
 * half at every eclipse entry and exit, at a point put in between the 30 s samples. The track is
 * fetched once a minute and the marker every second, so the split must follow the marker.
 */
export function splitTrack(
  points: readonly TrackPoint[],
  marker: { utcMs: number; longitudeDeg: number; latitudeDeg: number },
  eclipses: readonly EclipseSummary[],
): SplitTrack {
  const timed = points.map((point) => ({
    ms: Date.parse(point.utc),
    lonLat: [point.longitude_deg, point.latitude_deg] as LonLat,
  }));
  const spans = eclipses.map((eclipse) => [Date.parse(eclipse.entry), Date.parse(eclipse.exit)]);
  const inEclipse = (ms: number) => spans.some(([entry, exit]) => entry <= ms && ms < exit);
  const first = timed[0]?.ms ?? marker.utcMs;
  const last = timed.at(-1)?.ms ?? marker.utcMs;
  const cuts: TimedPoint[] = spans
    .flat()
    .filter((ms) => first < ms && ms < last && ms !== marker.utcMs)
    .map((ms) => ({ ms, lonLat: pointAt(timed, ms) }));
  const here = { ms: marker.utcMs, lonLat: [marker.longitudeDeg, marker.latitudeDeg] as LonLat };
  const cutTimes = new Set([here.ms, ...cuts.map((cut) => cut.ms)]);
  const ordered = [...timed.filter((point) => point.ms !== here.ms), here, ...cuts].sort(
    (a, b) => a.ms - b.ms,
  );

  const past: TrackRun[] = [];
  const future: TrackRun[] = [];
  let run: TimedPoint[] = [];
  const close = () => {
    // A run is in eclipse or not all along, so its first stretch says which.
    const probe = run.length > 1 ? (run[0].ms + run[1].ms) / 2 : run[0].ms;
    const drawn = { points: run.map((point) => point.lonLat), inEclipse: inEclipse(probe) };
    (run[0].ms < here.ms ? past : future).push(drawn);
  };
  for (const point of ordered) {
    run.push(point);
    if (cutTimes.has(point.ms)) {
      if (run.length > 1) close();
      run = [point];
    }
  }
  // A marker past the track's end still starts a future, of the marker alone.
  if (run.length > 1 || future.length === 0) close();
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
