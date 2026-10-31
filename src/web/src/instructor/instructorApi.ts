/** The ops service's Scenarios and runs, which only S13 reads. */
export const SCENARIOS_URL = "/api/ops/scenarios";

/** One Scenario file as S13 lists it; `problem` says why it can't be run, if it can't. */
export type ListedScenario = {
  id: string;
  title: string;
  version: number | null;
  purpose: string | null;
  length_hours: number | null;
  /** Each Fault described without its draw. */
  faults: string[];
  /** Where its Scenario clock starts; null when the file can't be run. */
  starts_at: string | null;
  problem: string | null;
  last_run_ended_at: string | null;
};

const isText = (value: unknown): value is string => typeof value === "string";
const isTextOrNull = (value: unknown) => value === null || isText(value);
const isNumberOrNull = (value: unknown) => value === null || typeof value === "number";
const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

function isListedScenario(value: unknown): value is ListedScenario {
  return (
    isRecord(value) &&
    isText(value.id) &&
    isText(value.title) &&
    isNumberOrNull(value.version) &&
    isTextOrNull(value.purpose) &&
    isNumberOrNull(value.length_hours) &&
    Array.isArray(value.faults) &&
    value.faults.every(isText) &&
    isTextOrNull(value.starts_at) &&
    isTextOrNull(value.problem) &&
    isTextOrNull(value.last_run_ended_at)
  );
}

/** Check the Scenario list. */
export function parseScenarios(body: unknown): ListedScenario[] {
  if (!Array.isArray(body) || !body.every(isListedScenario)) throw new Error("Not Scenarios");
  return body;
}
