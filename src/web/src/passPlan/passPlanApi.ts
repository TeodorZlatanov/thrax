import { isMadeBy, type MadeBy } from "../names/madeBy";
import { isRecord } from "../telemetry/yamcsApi";
import { askThrax } from "../session/askThrax";

/** Where ops proposes who gets each station over the next 24 hours. */
export const PASS_PLAN_URL = "/api/ops/pass-plan";

/** How much a spacecraft's Passes weigh when another wants the same station. */
export const PRIORITIES = ["HIGH", "NORMAL", "LOW"] as const;

export type Priority = (typeof PRIORITIES)[number];

/** One Pass's points, part by part. */
export type PassPoints = {
  priority: number;
  waiting: number;
  withoutContact: number;
  quality: number;
  total: number;
};

/** One of the two Passes in a conflict, with its points. */
export type WeighedPass = {
  spacecraft: number;
  passId: string;
  aosMs: number;
  losMs: number;
  maxElevationDeg: number;
  points: PassPoints;
};

/** A Station conflict, and who the plan gives the station to; the earlier AOS first. */
export type PlannedConflict = {
  id: string;
  stationId: string;
  startMs: number;
  endMs: number;
  passes: [WeighedPass, WeighedPass];
  getsTheStation: number;
  /** "begun": the overlap has begun, so it stays as it is. */
  decidedBy: "points" | "hand" | "begun";
  /** Who gets the station if the plan isn't approved. */
  stands: number;
};

/** The approved plan the stations follow. */
export type ApprovedPlan = {
  approvedAtMs: number;
  untilMs: number;
  /** The conflicts it says nothing of. */
  uncovered: number;
  /** Who approved it; null from before there were accounts. */
  by: MadeBy | null;
};

/** A Pass, and the parts of it in which the station serves its spacecraft. */
export type ServedPass = {
  spacecraft: number;
  passId: string;
  stationId: string;
  aosMs: number;
  losMs: number;
  served: { startMs: number; endMs: number }[];
};

/** How much contact a spacecraft gets over the 24 hours. */
export type PlannedContact = { passes: number; minutes: number; longestGapH: number };

/** One spacecraft's contact, by first to arrive and by the plan. */
export type PlannedSpacecraft = {
  spacecraft: number;
  priority: Priority;
  /** False when what waits on it, or when it was last heard, couldn't be read. */
  waitingKnown: boolean;
  firstToArrive: PlannedContact;
  planned: PlannedContact;
};

/** A proposed plan, or the spacecraft whose Passes it still waits for. */
export type PassPlanAnswer =
  | { kind: "computing"; waitingFor: number[] }
  | {
      kind: "plan";
      atMs: number;
      untilMs: number;
      conflicts: PlannedConflict[];
      passes: ServedPass[];
      spacecraft: PlannedSpacecraft[];
      /** Null while no approved plan reaches past now. */
      approved: ApprovedPlan | null;
    };

export type PassPlan = Extract<PassPlanAnswer, { kind: "plan" }>;

function record(value: unknown): Record<string, unknown> {
  if (!isRecord(value)) throw new Error("ops sent an unexpected Pass plan");
  return value;
}

function number(value: unknown): number {
  if (typeof value !== "number") throw new Error("ops sent a Pass plan without a number it needs");
  return value;
}

function text(value: unknown): string {
  if (typeof value !== "string") throw new Error("ops sent a Pass plan without a text it needs");
  return value;
}

function time(value: unknown): number {
  const ms = Date.parse(text(value));
  if (Number.isNaN(ms)) throw new Error("ops sent a Pass plan with a time that isn't one");
  return ms;
}

function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw new Error("ops sent a Pass plan without a list it needs");
  return value;
}

function oneOf<T extends string>(value: unknown, known: readonly T[]): T {
  const found = known.find((each) => each === value);
  if (found === undefined) throw new Error("ops sent a Pass plan with an unknown word");
  return found;
}

function parseWeighed(value: unknown): WeighedPass {
  const pass = record(value);
  const points = record(pass.points);
  return {
    spacecraft: number(pass.spacecraft),
    passId: text(pass.pass_id),
    aosMs: time(pass.aos),
    losMs: time(pass.los),
    maxElevationDeg: number(pass.max_elevation_deg),
    points: {
      priority: number(points.priority),
      waiting: number(points.waiting),
      withoutContact: number(points.without_contact),
      quality: number(points.quality),
      total: number(points.total),
    },
  };
}

function parseConflict(value: unknown): PlannedConflict {
  const conflict = record(value);
  const passes = list(conflict.passes);
  if (passes.length !== 2) throw new Error("ops sent a Station conflict without two Passes");
  return {
    id: text(conflict.id),
    stationId: text(conflict.station_id),
    startMs: time(conflict.overlap_start),
    endMs: time(conflict.overlap_end),
    passes: [parseWeighed(passes[0]), parseWeighed(passes[1])],
    getsTheStation: number(conflict.gets_the_station),
    decidedBy: oneOf(conflict.decided_by, ["points", "hand", "begun"]),
    stands: number(conflict.stands),
  };
}

function parseServed(value: unknown): ServedPass {
  const pass = record(value);
  return {
    spacecraft: number(pass.spacecraft),
    passId: text(pass.pass_id),
    stationId: text(pass.station_id),
    aosMs: time(pass.aos),
    losMs: time(pass.los),
    served: list(pass.served).map((each) => {
      const span = record(each);
      return { startMs: time(span.start), endMs: time(span.end) };
    }),
  };
}

function parseContact(value: unknown): PlannedContact {
  const contact = record(value);
  return {
    passes: number(contact.passes),
    minutes: number(contact.minutes),
    longestGapH: number(contact.longest_gap_h),
  };
}

function parseSpacecraft(value: unknown): PlannedSpacecraft {
  const spacecraft = record(value);
  return {
    spacecraft: number(spacecraft.spacecraft),
    priority: oneOf(spacecraft.priority, PRIORITIES),
    waitingKnown: spacecraft.waiting_known === true,
    firstToArrive: parseContact(spacecraft.first_to_arrive),
    planned: parseContact(spacecraft.planned),
  };
}

function parseApproved(value: unknown): ApprovedPlan | null {
  if (value === null) return null;
  const approved = record(value);
  return {
    approvedAtMs: time(approved.approved_at),
    untilMs: time(approved.until),
    uncovered: number(approved.uncovered),
    by: isMadeBy(approved.by) ? (approved.by ?? null) : null,
  };
}

/** Check ops's Pass plan; throws on a bad shape. */
export function parsePassPlan(body: unknown): PassPlanAnswer {
  const plan = record(body);
  if (plan.kind === "computing") {
    return { kind: "computing", waitingFor: list(plan.waiting_for).map(number) };
  }
  if (plan.kind !== "plan") throw new Error("ops sent an unexpected Pass plan");
  return {
    kind: "plan",
    atMs: time(plan.at),
    untilMs: time(plan.until),
    conflicts: list(plan.conflicts).map(parseConflict),
    passes: list(plan.passes).map(parseServed),
    spacecraft: list(plan.spacecraft).map(parseSpacecraft),
    approved: parseApproved(plan.approved),
  };
}

const UNREACHABLE = "Couldn't reach the ops service. Try again.";

async function send(path: string, method: "PUT" | "POST", body: object): Promise<unknown> {
  const response = await askThrax(`${PASS_PLAN_URL}/${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => {
    throw new Error(UNREACHABLE);
  });
  const answer: unknown = await response.json().catch(() => null);
  if (response.ok) return answer;
  const detail = isRecord(answer) ? answer.detail : null;
  throw new Error(typeof detail === "string" ? detail : UNREACHABLE);
}

/**
 * Give a conflict of the proposal to `spacecraft`, or with null back to its points; rejects with
 * the reason it is refused. The stations don't change until the plan is approved.
 */
export async function changeProposal(conflictId: string, spacecraft: number | null): Promise<void> {
  await send("change", "PUT", { conflict_id: conflictId, spacecraft });
}

/** The conflicts an approval decides: all but those already begun. */
export function openConflicts(plan: PassPlan): PlannedConflict[] {
  return plan.conflicts.filter((conflict) => conflict.decidedBy !== "begun");
}

/**
 * Have the stations follow `plan` as it was seen. Resolves with how many overlaps had begun by
 * then; rejects with the reason, such as a plan that has changed since.
 */
export async function approvePlan(plan: PassPlan): Promise<{ begun: number }> {
  const answer = record(
    await send("approve", "POST", {
      decisions: openConflicts(plan).map((conflict) => ({
        conflict_id: conflict.id,
        overlap_start: new Date(conflict.startMs).toISOString(),
        spacecraft: conflict.getsTheStation,
      })),
    }),
  );
  return { begun: number(answer.begun) };
}
