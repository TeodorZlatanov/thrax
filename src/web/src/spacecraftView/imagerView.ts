import type { SpacecraftModel } from "../mission/fleetApi";
import { footprintSideKm, gsdM } from "../payload/footprint";
import { CAMERA_HEIGHT_DEG } from "./cameras";
import { formatPlace, type SpacecraftPicture } from "./decidePicture";
import type { Moment, Place } from "./pictureApi";
import { IMAGER_AXIS, toInertial, type Vec3 } from "./rotation";
import { EARTH_RADIUS_KM, POLAR_SHARE } from "./wgs84";

const DEGREES = 180 / Math.PI;
/** Below this the Sun leaves a scene too dark to use, as `ops` flags its Images. */
const TOO_DARK_BELOW_DEG = 10;

/** A place on the ground as it is seen from the spacecraft. */
export type SeenGround = Place & {
  rangeKm: number;
  /** How high the Sun stands there. */
  sunElevationDeg: number;
};

/**
 * Where a line of sight, a unit direction in TEME, first meets the Earth; null when it misses.
 * Stretched along its axis by its flattening, the ellipsoid is a sphere of radius 1.
 */
export function groundSeen(
  moment: Pick<Moment, "positionKm" | "sunDirection" | "earthRotationDeg">,
  [lookX, lookY, lookZ]: Vec3,
): SeenGround | null {
  const [x, y, z] = moment.positionKm.map((part) => part / EARTH_RADIUS_KM);
  const from = [x, y, z / POLAR_SHARE];
  const along = [lookX, lookY, lookZ / POLAR_SHARE];
  const times = (a: readonly number[], b: readonly number[]) =>
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const [a, b, c] = [times(along, along), times(from, along), times(from, from) - 1];
  const inside = b * b - a * c;
  if (inside < 0 || b >= 0) return null;
  const range = (-b - Math.sqrt(inside)) / a;
  const met = from.map((part, index) => part + range * along[index]);
  // Straight up from the ellipsoid, which is what a latitude is measured by.
  const length = Math.hypot(met[0], met[1], met[2] / POLAR_SHARE);
  const up = [met[0] / length, met[1] / length, met[2] / POLAR_SHARE / length];
  const east = Math.atan2(met[1], met[0]) * DEGREES - moment.earthRotationDeg;
  return {
    latitudeDeg: Math.asin(up[2]) * DEGREES,
    longitudeDeg: ((((east + 180) % 360) + 360) % 360) - 180,
    rangeKm: range * EARTH_RADIUS_KM,
    sunElevationDeg: Math.asin(Math.min(1, Math.max(-1, times(up, moment.sunDirection)))) * DEGREES,
  };
}

/** What the imager looks at, in words. */
export type ImagerView =
  /** Nobody knows where it points, or where the spacecraft is. */
  | { kind: "unknown" }
  /**
   * Past the Earth: `toGoDeg` while it is turning back, or a Command it needs. Neither when its
   * mode already asks for the Earth and it isn't getting there.
   */
  | { kind: "space"; toGoDeg: number | null; needsCommand: boolean }
  | { kind: "ground"; place: string; scene: string; warning: string | null };

/** Decide what the Imager camera says; it counts a turn by the number the sentence gives. */
export function imagerView(
  { spacecraft, mode, toGoDeg }: Pick<SpacecraftPicture, "spacecraft" | "mode" | "toGoDeg">,
  moment: Moment | null,
  model: SpacecraftModel,
): ImagerView {
  if (!moment || spacecraft.kind === "none" || spacecraft.kind === "unknown") {
    return { kind: "unknown" };
  }
  const seen = groundSeen(moment, toInertial(spacecraft.attitude, IMAGER_AXIS));
  if (!seen) {
    const asksForEarth = mode === "NADIR" || mode === "TARGET";
    return {
      kind: "space",
      toGoDeg: asksForEarth ? toGoDeg : null,
      needsCommand: !asksForEarth,
    };
  }
  const { rangeKm, sunElevationDeg: sun } = seen;
  const swath = `Swath ${footprintSideKm(rangeKm, model).toFixed(1)} km`;
  const pixel = `${gsdM(rangeKm, model).toFixed(1)} m a pixel`;
  let warning: string | null = null;
  if (sun < 0) warning = "Night there. An Image would be too dark.";
  else if (sun < TOO_DARK_BELOW_DEG) {
    warning = `The Sun is ${Math.floor(sun)}° up there. An Image would be too dark.`;
  }
  return {
    kind: "ground",
    place: formatPlace(seen),
    scene: `${swath} · ${pixel} · ${rangeKm.toFixed(0)} km away`,
    warning,
  };
}

/** Half the swath's width as a share of the picture's height, at any distance. */
export function halfSwathShare(model: SpacecraftModel): number {
  return footprintSideKm(1, model) / 2 / (2 * Math.tan(CAMERA_HEIGHT_DEG / 2 / DEGREES));
}
