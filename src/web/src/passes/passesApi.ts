import {
  isMaintenanceWindow,
  type MaintenanceWindow,
  type NoOrbitData,
} from "../orbit/flightDynamicsApi";

/** One pass as `GET /api/fd/passes` lists it; azimuths in degrees clockwise from north. */
export type PassSummary = {
  id: string;
  station_id: string;
  aos: string;
  los: string;
  duration_s: number;
  max_elevation_deg: number;
  max_elevation_utc: string;
  aos_azimuth_deg: number;
  aos_compass: string;
  los_azimuth_deg: number;
  los_compass: string;
  sunlit_at_aos: boolean;
  /** Each eclipse entry (`sunlit` false) or exit (`sunlit` true) between AOS and LOS. */
  illumination_changes: { utc: string; sunlit: boolean }[];
  /** The first maintenance window of the station's that the pass overlaps at all, or null. */
  maintenance: MaintenanceWindow | null;
  /** An S-band Pass: its station can receive S-band; absent on answers from before S-band. */
  sband?: boolean;
};

/** `GET /api/fd/passes`: the passes still to end within 24 hours of the Sim Clock time. */
export type PassList = {
  kind: "passes";
  sim_clock_utc: string;
  element_set_epoch: string;
  passes: PassSummary[];
  /** Each station's first pass after the 24 hours, for the empty message. */
  after_24_hours: { station_id: string; next_pass: PassSummary | null }[];
};

/** `GET /api/fd/passes` or `/eclipses` while Flight Dynamics' first prediction is still running. */
export type PredictionsComputing = { kind: "computing"; sim_clock_utc: string };

/** Every answer `GET /api/fd/passes` gives. */
export type PassesAnswer = PassList | PredictionsComputing | NoOrbitData;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isPass(value: unknown): value is PassSummary {
  if (!isRecord(value)) return false;
  const strings = [
    "id",
    "station_id",
    "aos",
    "los",
    "max_elevation_utc",
    "aos_compass",
    "los_compass",
  ];
  const numbers = ["duration_s", "max_elevation_deg", "aos_azimuth_deg", "los_azimuth_deg"];
  return (
    strings.every((name) => typeof value[name] === "string") &&
    numbers.every((name) => Number.isFinite(value[name])) &&
    typeof value.sunlit_at_aos === "boolean" &&
    Array.isArray(value.illumination_changes) &&
    value.illumination_changes.every(
      (change) =>
        isRecord(change) && typeof change.utc === "string" && typeof change.sunlit === "boolean",
    ) &&
    (value.maintenance === null || isMaintenanceWindow(value.maintenance))
  );
}

/** Check the shape of a passes response; throws when it isn't one. */
export function parsePasses(body: unknown): PassesAnswer {
  const fail = () => {
    throw new Error("Flight Dynamics sent an unexpected passes response");
  };
  if (!isRecord(body)) return fail();
  if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
    return body as NoOrbitData;
  }
  if (body.kind === "computing" && typeof body.sim_clock_utc === "string") {
    return body as PredictionsComputing;
  }
  if (
    body.kind !== "passes" ||
    typeof body.sim_clock_utc !== "string" ||
    !Array.isArray(body.passes) ||
    !body.passes.every(isPass) ||
    !Array.isArray(body.after_24_hours) ||
    !body.after_24_hours.every(
      (entry) =>
        isRecord(entry) &&
        typeof entry.station_id === "string" &&
        (entry.next_pass === null || isPass(entry.next_pass)),
    )
  ) {
    return fail();
  }
  return body as PassList;
}

/** The spacecraft from one station at the Sim Clock time. */
export type StationLookAngles = {
  station_id: string;
  elevation_deg: number;
  azimuth_deg: number;
  azimuth_compass: string;
  range_km: number;
  above_mask: boolean;
};

/** `GET /api/fd/look-angles`: the spacecraft from every station at the Sim Clock time. */
export type LookAnglesNow = {
  kind: "look_angles";
  sim_clock_utc: string;
  element_set_epoch: string;
  stations: StationLookAngles[];
};

/** Check the shape of a look-angles response; throws when it isn't one. */
export function parseLookAngles(body: unknown): LookAnglesNow | NoOrbitData {
  const fail = () => {
    throw new Error("Flight Dynamics sent an unexpected look-angles response");
  };
  if (!isRecord(body)) return fail();
  if (body.kind === "no_orbit_data" && typeof body.next_fetch_at === "string") {
    return body as NoOrbitData;
  }
  const numbers = ["elevation_deg", "azimuth_deg", "range_km"];
  if (
    body.kind !== "look_angles" ||
    !Array.isArray(body.stations) ||
    !body.stations.every(
      (seen) =>
        isRecord(seen) &&
        typeof seen.station_id === "string" &&
        typeof seen.azimuth_compass === "string" &&
        typeof seen.above_mask === "boolean" &&
        numbers.every((name) => Number.isFinite(seen[name])),
    )
  ) {
    return fail();
  }
  return body as LookAnglesNow;
}

/** Where the spacecraft is in a station's sky; azimuth in degrees clockwise from north. */
export type SkyPathPoint = { utc: string; azimuth_deg: number; elevation_deg: number };

/** `GET /api/fd/passes/{id}`: one pass with its ground track and sky path from AOS to LOS. */
export type PassDetail = PassSummary & {
  kind: "pass";
  ground_track: { utc: string; latitude_deg: number; longitude_deg: number }[];
  sky_path: SkyPathPoint[];
};

function isTrackPoint(point: unknown): boolean {
  return (
    isRecord(point) && Number.isFinite(point.latitude_deg) && Number.isFinite(point.longitude_deg)
  );
}

function isSkyPathPoint(point: unknown): boolean {
  return (
    isRecord(point) &&
    typeof point.utc === "string" &&
    !Number.isNaN(Date.parse(point.utc)) &&
    Number.isFinite(point.azimuth_deg) &&
    Number.isFinite(point.elevation_deg) &&
    (point.elevation_deg as number) >= -90 &&
    (point.elevation_deg as number) <= 90
  );
}

/** Check the shape of a one-pass response; throws when it isn't one. */
export function parsePassDetail(body: unknown): PassDetail {
  if (
    !isPass(body) ||
    (body as Record<string, unknown>).kind !== "pass" ||
    !Array.isArray((body as Record<string, unknown>).ground_track) ||
    !((body as Record<string, unknown>).ground_track as unknown[]).every(isTrackPoint) ||
    !Array.isArray((body as Record<string, unknown>).sky_path) ||
    !((body as Record<string, unknown>).sky_path as unknown[]).every(isSkyPathPoint)
  ) {
    throw new Error("Flight Dynamics sent an unexpected pass response");
  }
  return body as PassDetail;
}
