import type { SpacecraftModel } from "../mission/fleetApi";
import { gsdM } from "./footprint";
import type { Image, ViewedScene } from "./payloadApi";

/** An Image's Sentinel-2 View: the scene to show, or why there is none. */
export type ViewStatus = { scene: ViewedScene } | { missing: string };

/** Whether an Image has a View; null before it has come down, when none is due. */
export function viewStatus(image: Image): ViewStatus | null {
  if (image.downlinked_at === null) return null;
  if (image.sentinel_view?.scene) return { scene: image.sentinel_view.scene };
  if (image.sentinel_view) return { missing: "No clear Sentinel-2 scene" };
  if (image.latitude_deg === null) return { missing: "No footprint, so no Sentinel-2 View" };
  return { missing: "Sentinel-2 View not fetched yet" };
}

/** What the View's dialog says under the picture, and the picture's text alternative. */
export type ViewCaption = {
  taken: string;
  resolution: string;
  notice: string;
  alternative: string;
};

const MINUTE_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;
const DAY_MS = 24 * HOUR_MS;

/** "10 days", "1 day", "4 hours", "30 minutes": whole units, rounded down. */
function ageText(ageMs: number): string {
  const [size, unit] =
    ageMs >= DAY_MS
      ? [DAY_MS, "day"]
      : ageMs >= HOUR_MS
        ? [HOUR_MS, "hour"]
        : [MINUTE_MS, "minute"];
  const count = Math.floor(ageMs / size);
  return `${count} ${unit}${count === 1 ? "" : "s"}`;
}

/** "20 Nov 2026", in UTC. */
function dayText(at: Date): string {
  return at.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** The caption of the View of `image`, which a `model`'s imager took; it shows `scene`. */
export function viewCaption(image: Image, scene: ViewedScene, model: SpacecraftModel): ViewCaption {
  const at = new Date(scene.at);
  const age = ageText(Date.parse(image.captured_at) - at.getTime());
  const pixel = `${Number(scene.metres_per_pixel.toFixed(1))} m a pixel.`;
  const range = image.slant_range_km;
  return {
    taken: `Sentinel-2, ${dayText(at)} ${at.toISOString().slice(11, 16)} UTC · ${age} before this Image`,
    resolution:
      range === null
        ? pixel
        : `${pixel} The imager's GSD here: ${gsdM(range, model).toFixed(1)} m.`,
    notice: `Contains modified Copernicus Sentinel data ${at.getUTCFullYear()}`,
    alternative: `Sentinel-2 scene of the ground ${image.file_name} covered, ${dayText(at)}`,
  };
}
