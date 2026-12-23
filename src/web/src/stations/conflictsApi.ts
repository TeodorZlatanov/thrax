import { isRecord } from "../telemetry/yamcsApi";
import { askThrax } from "../session/askThrax";

export const CONFLICTS_URL = "/api/stations/conflicts";

/** One of the two Passes that want the station at once. */
export type ConflictingPass = {
  /** The spacecraft, by catalogue number. */
  spacecraft: number;
  passId: string;
  aos: string;
  los: string;
  maxElevationDeg: number;
  /** The spacecraft's next usable Pass over any station; null when none is predicted. */
  nextAos: string | null;
};

/** A Station conflict: one station in view of two spacecraft at once, the earlier AOS first. */
export type StationConflict = {
  id: string;
  stationId: string;
  overlapStart: string;
  overlapEnd: string;
  passes: [ConflictingPass, ConflictingPass];
  /** Which spacecraft has the station from the overlap on. */
  getsTheStation: number;
  /** When the Operator chose it; null while the Pass that begins first keeps it. */
  chosenAt: string | null;
  /** Whether that choice came with an approved Pass plan. */
  fromPlan: boolean;
  /** The overlap has begun, so it can't be changed. */
  settled: boolean;
};

const isTime = (value: unknown): value is string =>
  typeof value === "string" && !Number.isNaN(Date.parse(value));

function parsePass(value: unknown): ConflictingPass {
  if (
    !isRecord(value) ||
    typeof value.spacecraft !== "number" ||
    typeof value.pass_id !== "string" ||
    !isTime(value.aos) ||
    !isTime(value.los) ||
    typeof value.max_elevation_deg !== "number" ||
    (value.next_aos !== null && !isTime(value.next_aos))
  ) {
    throw new Error("Not a conflicting Pass");
  }
  return {
    spacecraft: value.spacecraft,
    passId: value.pass_id,
    aos: value.aos,
    los: value.los,
    maxElevationDeg: value.max_elevation_deg,
    nextAos: value.next_aos,
  };
}

/** Check one Station conflict. */
export function parseConflict(value: unknown): StationConflict {
  if (
    !isRecord(value) ||
    typeof value.id !== "string" ||
    typeof value.station_id !== "string" ||
    !isTime(value.overlap_start) ||
    !isTime(value.overlap_end) ||
    !Array.isArray(value.passes) ||
    value.passes.length !== 2 ||
    typeof value.gets_the_station !== "number" ||
    (value.chosen_at !== null && !isTime(value.chosen_at)) ||
    typeof value.from_plan !== "boolean" ||
    typeof value.settled !== "boolean"
  ) {
    throw new Error("Not a Station conflict");
  }
  return {
    id: value.id,
    stationId: value.station_id,
    overlapStart: value.overlap_start,
    overlapEnd: value.overlap_end,
    passes: [parsePass(value.passes[0]), parsePass(value.passes[1])],
    getsTheStation: value.gets_the_station,
    chosenAt: value.chosen_at,
    fromPlan: value.from_plan,
    settled: value.settled,
  };
}

/** Check the Station conflicts of the next 24 hours, soonest overlap first. */
export function parseConflicts(body: unknown): StationConflict[] {
  if (!Array.isArray(body)) throw new Error("Not the Station conflicts");
  return body.map(parseConflict);
}

/** Give the station to `spacecraft`; rejects with the service's reason, such as a late choice. */
export async function chooseSpacecraft(
  conflictId: string,
  spacecraft: number,
): Promise<StationConflict> {
  const unreachable = "Couldn't reach the Ground Station Emulator. Try again.";
  const response = await askThrax(`${CONFLICTS_URL}/${encodeURIComponent(conflictId)}/choice`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ spacecraft }),
  }).catch(() => {
    throw new Error(unreachable);
  });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = isRecord(body) ? body.detail : null;
    throw new Error(typeof detail === "string" ? detail : unreachable);
  }
  return parseConflict(body);
}
