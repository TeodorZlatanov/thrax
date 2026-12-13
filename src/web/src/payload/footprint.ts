import type { Image } from "./payloadApi";

/** The MultiScape100's detector across track and its pixels, and its focal length, in km. */
const PIXELS_ACROSS = 4096;
const PIXEL_PITCH_KM = 5.5e-9;
const FOCAL_LENGTH_KM = 0.58e-3;
const KM_PER_DEGREE = 111.32;
const DAY_MS = 86_400_000;

/** The swath, the side of a square scene, at `slantRangeKm`: 19.4 km at 500 km. */
export function footprintSideKm(slantRangeKm: number): number {
  return (PIXELS_ACROSS * PIXEL_PITCH_KM * slantRangeKm) / FOCAL_LENGTH_KM;
}

/** The GSD at `slantRangeKm`, at right angles to any tilt, in metres: 4.7 m at 500 km. */
export function gsdM(slantRangeKm: number): number {
  return (footprintSideKm(slantRangeKm) * 1000) / PIXELS_ACROSS;
}

/** An Image's footprint on the globe: its number, and its outline as [lon, lat], closed. */
export type Footprint = { number: number; outline: [number, number][]; centre: [number, number] };

/**
 * The square outline of an Image's scene: centred on its footprint centre, one side along the
 * ground track's heading. A scene is under 20 km across, so the Earth is taken as flat across it.
 * Null for an Image with no footprint.
 */
export function footprint(image: Image): Footprint | null {
  const {
    latitude_deg: lat,
    longitude_deg: lon,
    slant_range_km: range,
    heading_deg: heading,
  } = image;
  if (lat === null || lon === null || range === null || heading === null) return null;
  const half = footprintSideKm(range) / 2;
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
export function recentFootprints(images: readonly Image[], nowMs: number): Footprint[] {
  return images
    .filter((image) => {
      const age = nowMs - Date.parse(image.captured_at);
      return age >= 0 && age <= DAY_MS;
    })
    .map(footprint)
    .filter((each) => each !== null);
}
