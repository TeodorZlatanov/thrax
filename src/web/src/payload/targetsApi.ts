import type { MissionAddresses } from "../mission/missionAddresses";
import type { NoOrbitData } from "../orbit/flightDynamicsApi";
import type { PredictionsComputing } from "../passes/passesApi";
import { isRecord } from "../telemetry/yamcsApi";

/** A place the Operator wants Images of, from `operations/targets/`; priority 1 comes first. */
export type AreaOfInterest = {
  id: string;
  name: string;
  latitude_deg: number;
  longitude_deg: number;
  priority: number;
  note: string | null;
};

/** `GET /api/fd/targets`: the Areas of Interest, and the files that aren't one. */
export type Targets = {
  areas: AreaOfInterest[];
  problems: { file: string; problem: string }[];
};

/** A window in which an Area of Interest is sunlit and within the off-nadir limit. */
export type ImagingOpportunity = {
  id: string;
  area_id: string;
  start: string;
  end: string;
  /** The window's least off-nadir angle: when a capture is taken. */
  best_at: string;
  off_nadir_deg: number;
  sun_elevation_deg: number;
};

/** `GET /api/fd/imaging-opportunities`: those still to end, soonest best moment first. */
export type OpportunityList = {
  kind: "opportunities";
  sim_clock_utc: string;
  element_set_epoch: string;
  off_nadir_limit_deg: number;
  opportunities: ImagingOpportunity[];
};

/** Every answer `GET /api/fd/imaging-opportunities` gives. */
export type OpportunitiesAnswer = OpportunityList | PredictionsComputing | NoOrbitData;

/** The mission's Areas of Interest, from its Flight Dynamics. */
export function targetsUrl(addresses: MissionAddresses): string {
  return `${addresses.flightDynamics}/targets`;
}

/** The mission's Imaging Opportunities, from its Flight Dynamics. */
export function opportunitiesUrl(addresses: MissionAddresses): string {
  return `${addresses.flightDynamics}/imaging-opportunities`;
}

function isArea(value: unknown): value is AreaOfInterest {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.name === "string" &&
    Number.isFinite(value.latitude_deg) &&
    Number.isFinite(value.longitude_deg) &&
    Number.isInteger(value.priority) &&
    (value.note === null || typeof value.note === "string")
  );
}

/** Check Flight Dynamics' Areas of Interest; throws when the answer isn't them. */
export function parseTargets(body: unknown): Targets {
  if (
    !isRecord(body) ||
    !Array.isArray(body.areas) ||
    !body.areas.every(isArea) ||
    !Array.isArray(body.problems) ||
    !body.problems.every(
      (each) => isRecord(each) && typeof each.file === "string" && typeof each.problem === "string",
    )
  ) {
    throw new Error("Flight Dynamics sent unexpected Areas of Interest");
  }
  return body as Targets;
}

function isOpportunity(value: unknown): value is ImagingOpportunity {
  return (
    isRecord(value) &&
    ["id", "area_id", "start", "end", "best_at"].every((name) => typeof value[name] === "string") &&
    Number.isFinite(value.off_nadir_deg) &&
    Number.isFinite(value.sun_elevation_deg)
  );
}

/** Check Flight Dynamics' Imaging Opportunities; throws when the answer isn't them. */
export function parseOpportunities(body: unknown): OpportunitiesAnswer {
  const fail = () => {
    throw new Error("Flight Dynamics sent unexpected Imaging Opportunities");
  };
  if (!isRecord(body)) return fail();
  if (body.kind === "no_orbit_data" || body.kind === "computing") {
    return body as NoOrbitData | PredictionsComputing;
  }
  if (
    body.kind !== "opportunities" ||
    typeof body.sim_clock_utc !== "string" ||
    !Number.isFinite(body.off_nadir_limit_deg) ||
    !Array.isArray(body.opportunities) ||
    !body.opportunities.every(isOpportunity)
  ) {
    return fail();
  }
  return body as OpportunityList;
}
