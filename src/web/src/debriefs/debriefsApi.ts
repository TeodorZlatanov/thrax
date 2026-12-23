import { isMadeBy, type MadeBy } from "../names/madeBy";
import type { FaultSettings } from "../instructor/instructorApi";
import { askThrax } from "../session/askThrax";

/** The ops service's debriefs, one for each Scenario run. */
export const DEBRIEFS_URL = "/api/ops/debriefs";

/** One run's debrief. */
export function debriefUrl(runId: number): string {
  return `${DEBRIEFS_URL}/${runId}`;
}

/** How a run ended: its planned length passed, the Instructor ended it, or its Simulator restarted. */
export type EndedBy = "plan" | "instructor" | "restart";

/** A run as S14 lists it; times are real UTC, except `clock_*` on the Scenario clock. */
export type DebriefRun = {
  id: number;
  scenario_id: string;
  title: string;
  version: number;
  started_at: string;
  ended_at: string | null;
  clock_start: string;
  clock_end: string | null;
  ended_by: EndedBy | null;
  signed: boolean;
};

/** A Fault as the debrief shows it; times are on the Scenario clock, measured ones in seconds. */
export type DebriefFault = {
  id: number;
  fault: FaultSettings;
  onset_at: string;
  source: "drawn" | "injected";
  cleared_at: string | null;
  known_in_advance: boolean;
  /** Whether its onset came before the run ended. */
  came: boolean;
  detect_after_s: number | null;
  diagnose_after_s: number | null;
  recover_after_s: number | null;
};

/** The record a timeline row opens: an Anomaly's number, a Procedure run's id, an entry's `day/id`. */
export type Opens = { kind: "anomaly" | "run" | "entry"; id: string };

/** One moment of the run, on the Scenario clock: the truth's, or the Operator's. */
export type TimelineRow = {
  at: string;
  side: "truth" | "operator";
  text: string;
  opens: Opens | null;
  /** Who did it; none for what no person did, or from before there were accounts. */
  by?: MadeBy | null;
};

/** The Operator's signed reflection; it never changes once signed. */
export type Reflection = {
  went_well: string;
  do_differently: string;
  signed_at: string;
  /** Who signed it; none from before there were accounts. */
  by?: MadeBy | null;
};

/** One Fault's place in a compared attempt: its times, or a different Fault drawn there. */
export type ComparedFault = {
  label: string;
  same: boolean;
  detect_after_s: number | null;
  diagnose_after_s: number | null;
  recover_after_s: number | null;
};

/** One attempt at the Scenario, for Compare. */
export type Attempt = { run_id: number; started_at: string; faults: ComparedFault[] };

/** One run's debrief. */
export type Debrief = {
  run: DebriefRun;
  faults: DebriefFault[];
  timeline: TimelineRow[];
  reflection: Reflection | null;
  /** This run, then the Scenario's earlier signed runs; empty with none to compare. */
  comparison: Attempt[];
};

function isAttempt(value: unknown): value is Attempt {
  return (
    isRecord(value) &&
    typeof value.run_id === "number" &&
    isText(value.started_at) &&
    Array.isArray(value.faults) &&
    value.faults.every(
      (fault) =>
        isRecord(fault) &&
        isText(fault.label) &&
        typeof fault.same === "boolean" &&
        isNumberOrNull(fault.detect_after_s) &&
        isNumberOrNull(fault.diagnose_after_s) &&
        isNumberOrNull(fault.recover_after_s),
    )
  );
}

function isReflection(value: unknown): value is Reflection {
  return (
    isRecord(value) &&
    isText(value.went_well) &&
    isText(value.do_differently) &&
    isText(value.signed_at) &&
    isMadeBy(value.by)
  );
}

const isText = (value: unknown): value is string => typeof value === "string";
const isTextOrNull = (value: unknown) => value === null || isText(value);
const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function isRun(value: unknown): value is DebriefRun {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isText(value.scenario_id) &&
    isText(value.title) &&
    typeof value.version === "number" &&
    isText(value.started_at) &&
    isTextOrNull(value.ended_at) &&
    isText(value.clock_start) &&
    isTextOrNull(value.clock_end) &&
    (value.ended_by === null ||
      ["plan", "instructor", "restart"].includes(value.ended_by as string)) &&
    typeof value.signed === "boolean"
  );
}

function isFault(value: unknown): value is DebriefFault {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    isRecord(value.fault) &&
    isText(value.fault.kind) &&
    isText(value.onset_at) &&
    (value.source === "drawn" || value.source === "injected") &&
    isTextOrNull(value.cleared_at) &&
    typeof value.known_in_advance === "boolean" &&
    typeof value.came === "boolean" &&
    isNumberOrNull(value.detect_after_s) &&
    isNumberOrNull(value.diagnose_after_s) &&
    isNumberOrNull(value.recover_after_s)
  );
}

function isRow(value: unknown): value is TimelineRow {
  return (
    isRecord(value) &&
    isText(value.at) &&
    (value.side === "truth" || value.side === "operator") &&
    isText(value.text) &&
    isMadeBy(value.by) &&
    (value.opens === null ||
      (isRecord(value.opens) &&
        ["anomaly", "run", "entry"].includes(value.opens.kind as string) &&
        isText(value.opens.id)))
  );
}

/** Check S14's run list. */
export function parseDebriefRuns(body: unknown): DebriefRun[] {
  if (!Array.isArray(body) || !body.every(isRun)) throw new Error("Not runs");
  return body;
}

/** Check one run's debrief. */
export function parseDebrief(body: unknown): Debrief {
  if (
    !isRecord(body) ||
    !isRun(body.run) ||
    !Array.isArray(body.faults) ||
    !body.faults.every(isFault) ||
    !Array.isArray(body.timeline) ||
    !body.timeline.every(isRow) ||
    !(body.reflection === null || isReflection(body.reflection)) ||
    !Array.isArray(body.comparison) ||
    !body.comparison.every(isAttempt)
  ) {
    throw new Error("Not a debrief");
  }
  return body as Debrief;
}

/** Sign the run's debrief with both answers; rejects with ops's reason. */
export async function signDebrief(
  runId: number,
  wentWell: string,
  doDifferently: string,
): Promise<Reflection> {
  let response: Response;
  try {
    response = await askThrax(`${debriefUrl(runId)}/sign`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ went_well: wentWell, do_differently: doDifferently }),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (answer as { detail?: unknown } | null)?.detail;
    throw new Error(isText(detail) ? detail : "Couldn't reach the ops service. Try again.");
  }
  if (!isReflection(answer)) throw new Error("Not a reflection");
  return answer;
}
