import { type EclipseSummary, isEclipse } from "../eclipses/eclipsesApi";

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
  /** The semi-major axis from the mean motion, less the Earth's equatorial radius. */
  mean_altitude_km: number;
  inclination_deg: number;
  eccentricity: number;
  /** The right ascension of the ascending node. */
  raan_deg: number;
  /** One revolution at the element set's mean motion. */
  period_min: number;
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
  /** Seconds past the Sim Clock time that the position is for: above 0 while previewing. */
  offset_s: number;
  clock_source: "sim" | "fallback";
  latitude_deg: number;
  longitude_deg: number;
  altitude_km: number;
  speed_km_per_s: number;
  /** Whether the spacecraft is out of the Earth's shadow at the state's own time. */
  sunlit: boolean;
  element_set_epoch: string;
  /** The circle of Earth that can see the spacecraft, as an angle at the Earth's centre. */
  footprint_radius_deg: number;
  subsolar_latitude_deg: number;
  subsolar_longitude_deg: number;
};

/** `GET /api/fd/spacecraft-state` before any element set: no position, but the Sun still. */
export type NoOrbitDataState = NoOrbitData & {
  sim_clock_utc: string;
  subsolar_latitude_deg: number;
  subsolar_longitude_deg: number;
};

/** A point of the ground track: where the spacecraft is overhead at that time. */
export type TrackPoint = { utc: string; latitude_deg: number; longitude_deg: number };

/** `GET /api/fd/track`: one orbit either side of `computed_for_utc`, and the orbit's ring. */
export type Track = {
  kind: "track";
  sim_clock_utc: string;
  offset_s: number;
  computed_for_utc: string;
  element_set_epoch: string;
  step_s: number;
  ground_track: TrackPoint[];
  /** One orbit from `computed_for_utc` at `step_s`, ending one period on; the Earth held still. */
  orbit_path: { latitude_deg: number; longitude_deg: number; altitude_km: number }[];
  /** The eclipses over the ground track's span, cut at its ends. */
  eclipses: EclipseSummary[];
};

/** Where a ground station value was taken from; no URL for Thrax's own defaults. */
export type Provenance = { name: string; url: string | null };

/** A planned outage, in UTC: the station hears nothing from `start` up to, not at, `end`. */
export type MaintenanceWindow = { start: string; end: string; reason: string };

/** One ground station from `GET /api/fd/stations`, every value with its Provenance. */
export type GroundStation = {
  id: string;
  name: string;
  location: {
    latitude_deg: number;
    longitude_deg: number;
    approximate: boolean;
    source: Provenance;
  };
  altitude: { metres: number; approximate: boolean; source: Provenance };
  elevation_mask: { degrees: number; source: Provenance };
  bands: { names: string[]; source: Provenance };
  /** Null for a receive-only station: it can't send Commands up. */
  uhf_transmit: {
    transmit_power: { watts: number; source: Provenance };
    antenna_gain: { dbic: number; source: Provenance };
  } | null;
  /** Null, or absent from a catalogue before S-band, for a station that can't receive S-band. */
  sband_receive?: { g_over_t: { db_per_k: number; source: Provenance } } | null;
  maintenance_windows: MaintenanceWindow[];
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
    !["nominal", "warning", "alarm"].includes(body.staleness as string) ||
    !["mean_altitude_km", "inclination_deg", "eccentricity", "raan_deg", "period_min"].every(
      (name) => Number.isFinite(body[name]),
    )
  ) {
    fail("element-set response");
  }
  return body as CurrentElementSet;
}

/** Check the shape of a spacecraft-state response; throws when it isn't one. */
export function parseSpacecraftState(body: unknown): SpacecraftState | NoOrbitDataState {
  if (!isRecord(body)) fail("spacecraft-state response");
  const sun = ["subsolar_latitude_deg", "subsolar_longitude_deg"];
  if (!sun.every((name) => Number.isFinite(body[name]))) fail("spacecraft-state response");
  if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
    return body as NoOrbitDataState;
  }
  const numbers = [
    "offset_s",
    "latitude_deg",
    "longitude_deg",
    "altitude_km",
    "speed_km_per_s",
    "footprint_radius_deg",
  ];
  if (
    body.kind !== "spacecraft_state" ||
    !numbers.every((name) => Number.isFinite(body[name])) ||
    typeof body.sunlit !== "boolean" ||
    typeof body.element_set_epoch !== "string"
  ) {
    fail("spacecraft-state response");
  }
  return body as SpacecraftState;
}

function isProvenance(value: unknown): value is Provenance {
  return isRecord(value) && typeof value.name === "string";
}

/** Whether `value` is a maintenance window from Flight Dynamics or the emulator. */
export function isMaintenanceWindow(value: unknown): value is MaintenanceWindow {
  return (
    isRecord(value) &&
    typeof value.start === "string" &&
    !Number.isNaN(Date.parse(value.start)) &&
    typeof value.end === "string" &&
    !Number.isNaN(Date.parse(value.end)) &&
    typeof value.reason === "string"
  );
}

function isGroundStation(value: unknown): value is GroundStation {
  if (!isRecord(value) || typeof value.id !== "string" || typeof value.name !== "string") {
    return false;
  }
  const { location, altitude, elevation_mask: mask, bands } = value;
  return (
    isRecord(location) &&
    Number.isFinite(location.latitude_deg) &&
    Number.isFinite(location.longitude_deg) &&
    isProvenance(location.source) &&
    isRecord(altitude) &&
    Number.isFinite(altitude.metres) &&
    isProvenance(altitude.source) &&
    isRecord(mask) &&
    Number.isFinite(mask.degrees) &&
    isProvenance(mask.source) &&
    isRecord(bands) &&
    Array.isArray(bands.names) &&
    isProvenance(bands.source) &&
    (value.uhf_transmit === null || isRecord(value.uhf_transmit)) &&
    Array.isArray(value.maintenance_windows) &&
    value.maintenance_windows.every(isMaintenanceWindow)
  );
}

/** Check the shape of the stations response; throws when it isn't one. */
export function parseStations(body: unknown): GroundStation[] {
  if (!isRecord(body) || !Array.isArray(body.stations) || !body.stations.every(isGroundStation)) {
    fail("stations response");
  }
  return body.stations;
}

/** Check the shape of a track response; throws when it isn't one. */
export function parseTrack(body: unknown): Track | NoOrbitData {
  if (!isRecord(body)) fail("track response");
  if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
    return body as NoOrbitData;
  }
  const finite = (point: unknown, names: string[]) =>
    isRecord(point) && names.every((name) => Number.isFinite(point[name]));
  if (
    body.kind !== "track" ||
    typeof body.computed_for_utc !== "string" ||
    typeof body.element_set_epoch !== "string" ||
    !Number.isFinite(body.step_s) ||
    !Array.isArray(body.ground_track) ||
    !body.ground_track.every(
      (point) => finite(point, ["latitude_deg", "longitude_deg"]) && typeof point.utc === "string",
    ) ||
    !Array.isArray(body.orbit_path) ||
    body.orbit_path.length < 2 ||
    !body.orbit_path.every((point) =>
      finite(point, ["latitude_deg", "longitude_deg", "altitude_km"]),
    ) ||
    !Array.isArray(body.eclipses) ||
    !body.eclipses.every(isEclipse)
  ) {
    fail("track response");
  }
  return body as Track;
}
