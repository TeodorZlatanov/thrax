import type { SpacecraftModel } from "../mission/fleetApi";
import { IMAGERS } from "./imagers";
import type { Image } from "./payloadApi";

const KM_PER_DEGREE = 111.32;
const DAY_MS = 86_400_000;

/** The swath, the side of a square scene, at `slantRangeKm`: at 500 km, 19.4 km for the 6U. */
export function footprintSideKm(slantRangeKm: number, model: SpacecraftModel): number {
  return (gsdM(slantRangeKm, model) * IMAGERS[model].pixelsAcross) / 1000;
}

/**
 * The GSD at `slantRangeKm`, at right angles to any tilt, in metres: at 500 km, 4.7 m for the 6U
 * and 1.5 m for the 16U.
 */
export function gsdM(slantRangeKm: number, model: SpacecraftModel): number {
  const { pixelPitchUm, focalLengthMm } = IMAGERS[model];
  return (pixelPitchUm * slantRangeKm) / focalLengthMm;
}

/** An Image's footprint on the globe: its number, and its outline as [lon, lat], closed. */
export type Footprint = { number: number; outline: [number, number][]; centre: [number, number] };

/**
 * The square outline of an Image's scene: centred on its footprint centre, one side along the
 * ground track's heading. A scene is under 20 km across, so the Earth is taken as flat across it.
 * Null for an Image with no footprint.
 */
export function footprint(image: Image, model: SpacecraftModel): Footprint | null {
  const {
    latitude_deg: lat,
    longitude_deg: lon,
    slant_range_km: range,
    heading_deg: heading,
  } = image;
  if (lat === null || lon === null || range === null || heading === null) return null;
  const half = footprintSideKm(range, model) / 2;
  const along = (heading * Math.PI) / 180;
  // Along track, then across it to the right, each as km north and km east.
  const ahead = [Math.cos(along), Math.sin(along)];
  const right = [-Math.sin(along), Math.cos(along)];
  const kmPerDegreeEast = KM_PER_DEGREE * Math.cos((lat * Math.PI) / 180);
  const corner = (forward: number, side: number): [number, number] => {
    const north = (forward * ahead[0] + side * right[0]) * half;
    const east = (forward * ahead[1] + side * right[1]) * half;
    return [lon + east / kmPerDegreeEast, lat + north / KM_PER_DEGREE];
  };
  const corners = [corner(1, -1), corner(1, 1), corner(-1, 1), corner(-1, -1)];
  return { number: image.number, outline: [...corners, corners[0]], centre: [lon, lat] };
}

/** The footprints of the Images captured in the 24 hours up to `nowMs`, deleted ones too. */
export function recentFootprints(
  images: readonly Image[],
  nowMs: number,
  model: SpacecraftModel,
): Footprint[] {
  return images
    .filter((image) => {
      const age = nowMs - Date.parse(image.captured_at);
      return age >= 0 && age <= DAY_MS;
    })
    .map((image) => footprint(image, model))
    .filter((each) => each !== null);
}
