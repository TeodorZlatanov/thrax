import { opsMissionUrl, type MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";

/** Which bands an Image holds: the panchromatic one, or every band. */
export type Bands = "PAN" | "ALL";

/** One Image as the ops service's catalogue keeps it; times are the mission's UTC. */
export type Image = {
  number: number;
  file_name: string;
  captured_at: string;
  size_bytes: number;
  bands: Bands;
  /** The footprint centre; null when -Z missed the Earth. */
  latitude_deg: number | null;
  longitude_deg: number | null;
  slant_range_km: number | null;
  heading_deg: number | null;
  body_rate_deg_s: number | null;
  pointing_error_deg: number | null;
  adcs_mode: string | null;
  state: "onboard" | "downlinked" | "deleted";
  deleted_at: string | null;
  downlinked_at: string | null;
  /** Where the received file is kept: `bucket/IMG-000042-PAN`. */
  bucket_object: string | null;
  /** The angle between -Z and straight down; null from a file list or an older report. */
  off_nadir_deg: number | null;
  /** The body rate less the rate its ADCS mode commands; null from a file list or an older report. */
  rate_error_deg_s: number | null;
  /** Taken further off nadir than Imaging Opportunities go (30°): allowed, but too oblique. */
  beyond_off_nadir_limit: boolean;
  /** Taken turning against its ADCS mode by more than 0.05 °/s, so the scene smeared. */
  blurred: boolean;
  /** Not aimed at its ground: over 1° of pointing error, outside NADIR and TARGET, or at no ground. */
  off_target: boolean;
  /** Taken with the Sun under 10° over its footprint. */
  too_dark: boolean;
  /** The real cloud cover in % over the footprint at its hour; null until Open-Meteo has said. */
  cloud_cover_pct: number | null;
  /** What is known of its Sentinel-2 View; null until one is fetched, or before it comes down. */
  sentinel_view: KeptView | null;
};

/** A downlinked Image's Sentinel-2 View, without its picture. */
export type KeptView = {
  fetched_at: string;
  /** The scene it shows; null when no overpass of the year before shows it all clearly. */
  scene: ViewedScene | null;
};

/** The Sentinel-2 scene a View shows: when Sentinel-2 took it, and the size of its pixels. */
export type ViewedScene = { id: string; at: string; metres_per_pixel: number };

/** The mission's Image catalogue, newest first. */
export function imagesUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, "/api/ops/images");
}

/** The picture of an Image's Sentinel-2 View, a WebP. */
export function sentinelViewUrl(addresses: MissionAddresses, imageNumber: number): string {
  return opsMissionUrl(addresses, `/api/ops/images/${imageNumber}/sentinel-view`);
}

const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isTextOrNull = (value: unknown) => value === null || typeof value === "string";

function isViewedScene(value: unknown): value is ViewedScene {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.at === "string" &&
    typeof value.metres_per_pixel === "number"
  );
}

function isKeptView(value: unknown): value is KeptView {
  return (
    isRecord(value) &&
    typeof value.fetched_at === "string" &&
    (value.scene === null || isViewedScene(value.scene))
  );
}

function isImage(value: unknown): value is Image {
  return (
    isRecord(value) &&
    typeof value.number === "number" &&
    typeof value.file_name === "string" &&
    typeof value.captured_at === "string" &&
    typeof value.size_bytes === "number" &&
    (value.bands === "PAN" || value.bands === "ALL") &&
    isNumberOrNull(value.latitude_deg) &&
    isNumberOrNull(value.longitude_deg) &&
    isNumberOrNull(value.slant_range_km) &&
    isNumberOrNull(value.heading_deg) &&
    isNumberOrNull(value.body_rate_deg_s) &&
    isNumberOrNull(value.pointing_error_deg) &&
    isTextOrNull(value.adcs_mode) &&
    (value.state === "onboard" || value.state === "downlinked" || value.state === "deleted") &&
    isTextOrNull(value.deleted_at) &&
    isTextOrNull(value.downlinked_at) &&
    isTextOrNull(value.bucket_object) &&
    isNumberOrNull(value.rate_error_deg_s) &&
    typeof value.beyond_off_nadir_limit === "boolean" &&
    typeof value.blurred === "boolean" &&
    typeof value.off_target === "boolean" &&
    typeof value.too_dark === "boolean" &&
    isNumberOrNull(value.cloud_cover_pct) &&
    (value.sentinel_view === null || isKeptView(value.sentinel_view))
  );
}

/** Check the ops service's answer for the catalogue. */
export function parseImages(body: unknown): Image[] {
  if (!Array.isArray(body) || !body.every(isImage)) throw new Error("Not an Image catalogue");
  return body;
}

/** The Payload Store as the newest live Housekeeping gives it; null before any came down. */
export type PayloadStore = {
  used_mb: number | null;
  fill_pct: number | null;
  files: number | null;
  received_at: string | null;
  /** When the newest whole file list was made onboard. */
  file_list_at: string | null;
};

/** The mission's Payload Store, from the ops service. */
export function payloadStoreUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, "/api/ops/payload-store");
}

/** Check the ops service's answer for the Payload Store. */
export function parsePayloadStore(body: unknown): PayloadStore {
  if (
    !isRecord(body) ||
    !isNumberOrNull(body.used_mb) ||
    !isNumberOrNull(body.fill_pct) ||
    !isNumberOrNull(body.files) ||
    !isTextOrNull(body.received_at) ||
    !isTextOrNull(body.file_list_at)
  ) {
    throw new Error("Not a Payload Store");
  }
  return {
    used_mb: body.used_mb as number | null,
    fill_pct: body.fill_pct as number | null,
    files: body.files as number | null,
    received_at: body.received_at as string | null,
    file_list_at: body.file_list_at as string | null,
  };
}

/** Where a File Downlink is: waiting, sending, paused between S-band Passes, or ended. */
export type DownlinkState = "queued" | "sending" | "paused" | "completed" | "failed";

/** One File Downlink, as the ops service reads it from Yamcs's CFDP service. */
export type FileDownlink = {
  id: string;
  file_name: string;
  /** The Image's number; null for a file that isn't an Image's. */
  number: number | null;
  state: DownlinkState;
  bytes_received: number;
  bytes_total: number;
  started_at: string;
};

/** The mission's File Downlinks of the last 7 days, newest first. */
export function fileDownlinksUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, "/api/ops/file-downlinks");
}

const DOWNLINK_STATES: readonly string[] = ["queued", "sending", "paused", "completed", "failed"];

function isFileDownlink(value: unknown): value is FileDownlink {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.file_name === "string" &&
    isNumberOrNull(value.number) &&
    typeof value.state === "string" &&
    DOWNLINK_STATES.includes(value.state) &&
    typeof value.bytes_received === "number" &&
    typeof value.bytes_total === "number" &&
    typeof value.started_at === "string"
  );
}

/** Check the ops service's answer for the File Downlinks. */
export function parseFileDownlinks(body: unknown): FileDownlink[] {
  if (!Array.isArray(body) || !body.every(isFileDownlink)) throw new Error("Not File Downlinks");
  return body;
}
