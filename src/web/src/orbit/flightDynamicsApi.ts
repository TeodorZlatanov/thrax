/** The last request Flight Dynamics made to CelesTrak. */
export type FetchAttempt = {
  at: string;
  outcome: "success" | "failure";
  message: string;
};

/** `GET /api/fd/element-set` when an element set is in use. */
export type CurrentElementSet = {
  kind: "element_set";
  source: "CelesTrak";
  catalogue_number: number;
  epoch: string;
  fetched_at: string;
  age_hours: number;
  staleness: "nominal" | "warning" | "alarm";
  last_attempt: FetchAttempt | null;
  next_fetch_at: string;
};

/** Either Flight Dynamics endpoint before any element set has arrived. */
export type NoOrbitData = {
  kind: "no_orbit_data";
  last_attempt: FetchAttempt | null;
  next_fetch_at: string;
};

/** `GET /api/fd/spacecraft-state`: BALKAN-2-SIM's predicted position at Sim Clock time. */
export type SpacecraftState = {
  kind: "spacecraft_state";
  sim_clock_utc: string;
  clock_source: "sim" | "fallback";
  latitude_deg: number;
  longitude_deg: number;
  altitude_km: number;
  speed_km_per_s: number;
  element_set_epoch: string;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function fail(what: string): never {
  throw new Error(`Flight Dynamics sent an unexpected ${what}`);
}

/** Check the shape of an element-set response; throws when it isn't one. */
export function parseElementSet(body: unknown): CurrentElementSet | NoOrbitData {
  if (!isRecord(body) || typeof body.next_fetch_at !== "string") fail("element-set response");
  if (body.kind === "no_orbit_data") return body as NoOrbitData;
  if (
    body.kind !== "element_set" ||
    typeof body.epoch !== "string" ||
    typeof body.age_hours !== "number" ||
    !["nominal", "warning", "alarm"].includes(body.staleness as string)
  ) {
    fail("element-set response");
  }
  return body as CurrentElementSet;
}

/** Check the shape of a spacecraft-state response; throws when it isn't one. */
export function parseSpacecraftState(body: unknown): SpacecraftState | NoOrbitData {
  if (!isRecord(body)) fail("spacecraft-state response");
  if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
    return body as NoOrbitData;
  }
  const numbers = ["latitude_deg", "longitude_deg", "altitude_km", "speed_km_per_s"];
  if (
    body.kind !== "spacecraft_state" ||
    !numbers.every((name) => Number.isFinite(body[name])) ||
    typeof body.element_set_epoch !== "string"
  ) {
    fail("spacecraft-state response");
  }
  return body as SpacecraftState;
}
