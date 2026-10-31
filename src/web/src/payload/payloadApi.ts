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
  state: "onboard" | "deleted";
  deleted_at: string | null;
};

/** The mission's Image catalogue, newest first. */
export function imagesUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, "/api/ops/images");
}

const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isTextOrNull = (value: unknown) => value === null || typeof value === "string";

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
    (value.state === "onboard" || value.state === "deleted") &&
    isTextOrNull(value.deleted_at)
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
