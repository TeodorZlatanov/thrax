import type { MissionAddresses } from "../mission/missionAddresses";
import { SPACECRAFT_MODELS, type SpacecraftModel } from "../mission/fleetApi";
import { isRecord } from "../telemetry/yamcsApi";
import { between, type Quaternion, type Vec3 } from "./rotation";

/** A place on the ground, as `ADCS_TARGET` takes it. */
export type Place = { latitudeDeg: number; longitudeDeg: number };

/** Whether two places are one, or both are none. */
export function samePlace(a: Place | null, b: Place | null): boolean {
  return a?.latitudeDeg === b?.latitudeDeg && a?.longitudeDeg === b?.longitudeDeg;
}

/** What the spacecraft looks like, and the most its arrays give. */
export type SpacecraftShape = {
  model: SpacecraftModel;
  /** X by Y by Z; +Y is the array face and -Z the imager's. */
  sizeMm: Vec3;
  wingWidthMm: number;
  wingLengthMm: number;
  solarGenerationW: number;
  hasImager: boolean;
};

/** The attitude each ADCS mode asks for at one moment. */
export type ExpectedAttitudes = {
  sun: Quaternion;
  /** Following the Sun about the imager's axis. */
  nadir: Quaternion;
  /** As NADIR holds for an Image. */
  nadirAlongTrack: Quaternion;
  /** At the place asked about; null without one, or while it is below the horizon. */
  target: Quaternion | null;
};

/** One moment of the stretch; every direction and position is in TEME. */
export type Moment = {
  atMs: number;
  positionKm: Vec3;
  velocityKmPerS: Vec3;
  sunDirection: Vec3;
  inEclipse: boolean;
  earthRotationDeg: number;
  latitudeDeg: number;
  longitudeDeg: number;
  attitudes: ExpectedAttitudes;
};

/** Consecutive moments, and the place their TARGET attitudes are for; null for none. */
export type Stretch = { moments: readonly Moment[]; place: Place | null };

/** Flight Dynamics' answer for the 3D view: the next stretch, or what there is without an orbit. */
export type PictureAnswer =
  | ({
      kind: "picture";
      shape: SpacecraftShape;
      ageHours: number;
      staleness: "nominal" | "warning" | "alarm";
    } & Stretch)
  | {
      kind: "no_orbit_data";
      shape: SpacecraftShape;
      sunDirection: Vec3;
      nextFetchAt: string;
    };

/** How much of the clock's time one answer covers, in the browser's: a minute. */
const COVERS_S = 60;
const LONGEST_S = 3600;

/** Where to ask for the next minute at the clock's speed, aimed at `place` when there is one. */
export function pictureUrl(
  addresses: Pick<MissionAddresses, "flightDynamics">,
  speed: number,
  place: Place | null = null,
): string {
  const asked = new URLSearchParams({
    ahead_s: String(Math.min(LONGEST_S, COVERS_S * Math.max(1, speed))),
  });
  if (place) {
    asked.set("latitude_deg", String(place.latitudeDeg));
    asked.set("longitude_deg", String(place.longitudeDeg));
  }
  return `${addresses.flightDynamics}/picture?${asked.toString()}`;
}

function fail(what: string): never {
  throw new Error(`Flight Dynamics sent an unexpected ${what}`);
}

function numbers(value: unknown, count: number, what: string): readonly number[] {
  if (
    !Array.isArray(value) ||
    value.length !== count ||
    !value.every((each) => typeof each === "number" && Number.isFinite(each))
  ) {
    fail(what);
  }
  return value;
}

// `numbers` has counted them, which the type can't see.
const vector = (value: unknown, what: string) => numbers(value, 3, what) as unknown as Vec3;
const attitude = (value: unknown) => numbers(value, 4, "attitude") as unknown as Quaternion;

function number(value: unknown, what: string): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fail(what);
}

function parseShape(value: unknown): SpacecraftShape {
  if (!isRecord(value)) fail("shape");
  const model = SPACECRAFT_MODELS.find((each) => each === value.model) ?? fail("model");
  return {
    model,
    sizeMm: vector(value.size_mm, "size"),
    wingWidthMm: number(value.wing_width_mm, "wing"),
    wingLengthMm: number(value.wing_length_mm, "wing"),
    solarGenerationW: number(value.solar_generation_w, "generation"),
    hasImager: value.has_imager === true,
  };
}

function parsePlace(value: unknown): Place | null {
  if (value === null || value === undefined) return null;
  if (!isRecord(value)) fail("place");
  return {
    latitudeDeg: number(value.latitude_deg, "latitude"),
    longitudeDeg: number(value.longitude_deg, "longitude"),
  };
}

function parseMoment(value: unknown): Moment {
  if (!isRecord(value) || typeof value.utc !== "string" || !isRecord(value.attitudes)) {
    fail("moment");
  }
  const asked = value.attitudes;
  return {
    atMs: Date.parse(value.utc),
    positionKm: vector(value.position_km, "position"),
    velocityKmPerS: vector(value.velocity_km_per_s, "velocity"),
    sunDirection: vector(value.sun_direction, "Sun"),
    inEclipse: value.in_eclipse === true,
    earthRotationDeg: number(value.earth_rotation_deg, "Earth rotation"),
    latitudeDeg: number(value.latitude_deg, "latitude"),
    longitudeDeg: number(value.longitude_deg, "longitude"),
    attitudes: {
      sun: attitude(asked.sun),
      nadir: attitude(asked.nadir),
      nadirAlongTrack: attitude(asked.nadir_along_track),
      target: asked.target === null ? null : attitude(asked.target),
    },
  };
}

/** Check Flight Dynamics' `/picture` answer; throws on a bad shape. */
export function parsePicture(body: unknown): PictureAnswer {
  if (!isRecord(body)) fail("picture");
  const shape = parseShape(body.shape);
  if (body.kind === "no_orbit_data") {
    if (typeof body.next_fetch_at !== "string") fail("next fetch");
    return {
      kind: "no_orbit_data",
      shape,
      sunDirection: vector(body.sun_direction, "Sun"),
      nextFetchAt: body.next_fetch_at,
    };
  }
  if (body.kind !== "picture" || !Array.isArray(body.moments) || body.moments.length < 2) {
    fail("picture");
  }
  const staleness = (["nominal", "warning", "alarm"] as const).find((s) => s === body.staleness);
  return {
    kind: "picture",
    shape,
    ageHours: number(body.age_hours, "age"),
    staleness: staleness ?? fail("staleness"),
    place: parsePlace(body.place),
    moments: body.moments.map(parseMoment),
  };
}

function mix(a: Vec3, b: Vec3, share: number): Vec3 {
  return [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share, a[2] + (b[2] - a[2]) * share];
}

/** How many moments before the present are kept: a packet may be sampled a minute ago. */
const EARLIER_MOMENTS = 30;

/** A new stretch with what was just before it, to judge a packet by when it was sampled. */
export function joinStretches(before: Stretch | null, next: Stretch): Stretch {
  const { moments, place } = next;
  const [{ atMs: startMs }] = moments;
  // Only a stretch that reached the new one is what was before it: the clock may have jumped.
  const reaches = before !== null && before.moments[before.moments.length - 1].atMs >= startMs;
  if (!reaches || !samePlace(before.place, place)) return { moments, place };
  const earlier = before.moments.filter(({ atMs }) => atMs < startMs).slice(-EARLIER_MOMENTS);
  return { moments: [...earlier, ...moments], place };
}

/**
 * The moment at `nowMs`, stepped between the two around it; `held` once the stretch has run out,
 * when it stays at its last moment.
 */
export function momentAt(
  moments: readonly Moment[],
  nowMs: number,
): { moment: Moment; held: boolean } {
  const last = moments[moments.length - 1];
  if (nowMs >= last.atMs) return { moment: last, held: true };
  const after = Math.max(
    1,
    moments.findIndex((each) => each.atMs > nowMs),
  );
  const [from, to] = [moments[after - 1], moments[after]];
  const share = Math.min(1, Math.max(0, (nowMs - from.atMs) / (to.atMs - from.atMs)));
  const nearest = share < 0.5 ? from : to;
  // The short way round at the date line, and when the Earth's turning passes 360°.
  const degrees = (a: number, b: number) =>
    a + (((((b - a + 540) % 360) + 360) % 360) - 180) * share;
  const { target } = from.attitudes;
  return {
    held: false,
    moment: {
      ...nearest,
      atMs: nowMs,
      positionKm: mix(from.positionKm, to.positionKm, share),
      velocityKmPerS: mix(from.velocityKmPerS, to.velocityKmPerS, share),
      sunDirection: mix(from.sunDirection, to.sunDirection, share),
      earthRotationDeg: degrees(from.earthRotationDeg, to.earthRotationDeg),
      latitudeDeg: from.latitudeDeg + (to.latitudeDeg - from.latitudeDeg) * share,
      longitudeDeg: ((degrees(from.longitudeDeg, to.longitudeDeg) + 540) % 360) - 180,
      attitudes: {
        sun: between(from.attitudes.sun, to.attitudes.sun, share),
        nadir: between(from.attitudes.nadir, to.attitudes.nadir, share),
        nadirAlongTrack: between(
          from.attitudes.nadirAlongTrack,
          to.attitudes.nadirAlongTrack,
          share,
        ),
        target:
          target && to.attitudes.target
            ? between(target, to.attitudes.target, share)
            : nearest.attitudes.target,
      },
    },
  };
}
