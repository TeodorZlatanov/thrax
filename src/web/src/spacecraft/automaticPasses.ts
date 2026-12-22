import { isRecord } from "../telemetry/yamcsApi";

/** Where ops answers each flying spacecraft's last Automatic Pass. */
export const AUTOMATIC_PASSES_URL = "/api/ops/automatic-passes";

/** How a Command's verification can end, as ops reads Yamcs's command history. */
const OUTCOMES = ["COMPLETED", "FAILED", "TIMED OUT", "REMOVED"] as const;

type Outcome = (typeof OUTCOMES)[number];

/** A spacecraft's last Automatic Pass: each outcome is null while its Command is on its way. */
type LastAutomaticPass = {
  atMs: number;
  station: string | null;
  ping: Outcome | null;
  /** The DUMP that followed; null when none was sent. */
  dump: { outcome: Outcome | null } | null;
};

/** A spacecraft's last Automatic Pass of the last day, or why it isn't known. */
export type AutomaticPassState = {
  /** False when ops couldn't read the spacecraft's Yamcs, or ops itself isn't answering. */
  known: boolean;
  last: LastAutomaticPass | null;
};

/** The line under a Spacecraft card's switch: the last Automatic Pass, or why there is none. */
export type AutomaticPassLine =
  | { kind: "text"; text: string }
  | { kind: "last"; station: string; time: string; ended: string };

/** Throw for an answer from ops that isn't the shape expected, naming what it should have been. */
function fail(what: string): never {
  throw new Error(`ops sent an unexpected ${what}`);
}

function isOutcome(value: unknown): value is Outcome {
  return OUTCOMES.some((outcome) => outcome === value);
}

function outcomeOf(value: unknown): Outcome | null {
  if (value !== null && !isOutcome(value)) fail("last Automatic Pass");
  return value;
}

function parseLast(value: unknown): LastAutomaticPass | null {
  if (value === null) return null;
  if (!isRecord(value) || typeof value.at !== "string") fail("last Automatic Pass");
  const atMs = Date.parse(value.at);
  const { station, dump } = value;
  if (Number.isNaN(atMs) || (station !== null && typeof station !== "string")) {
    fail("last Automatic Pass");
  }
  if (dump !== null && !isRecord(dump)) fail("last Automatic Pass");
  return {
    atMs,
    station,
    ping: outcomeOf(value.ping),
    dump: dump === null ? null : { outcome: outcomeOf(dump.outcome) },
  };
}

/** Check ops's answer: each flying spacecraft's state, by its mission; throws on a bad shape. */
export function parseAutomaticPasses(body: unknown): Map<string, AutomaticPassState> {
  if (!Array.isArray(body)) fail("Automatic Passes answer");
  return new Map(
    body.map((each: unknown) => {
      if (!isRecord(each) || typeof each.mission !== "string" || typeof each.known !== "boolean") {
        fail("Automatic Pass of a spacecraft");
      }
      return [each.mission, { known: each.known, last: parseLast(each.last) }];
    }),
  );
}

function ended(outcome: Outcome | null): string {
  return outcome === null ? "on its way" : outcome.toLowerCase();
}

function howItEnded({ ping, dump }: LastAutomaticPass): string {
  if (dump === null) return `PING ${ended(ping)}`;
  if (dump.outcome === "COMPLETED") return "PING, DUMP completed";
  return `PING ${ended(ping)}, DUMP ${ended(dump.outcome)}`;
}

/**
 * What the line under a card's switch says. Null before ops has answered for the spacecraft, as
 * while the screen loads or just after it is added: nothing is known yet, and nothing is wrong.
 */
export function automaticPassLine(
  state: AutomaticPassState | undefined,
  on: boolean,
): AutomaticPassLine | null {
  if (!on) return { kind: "text", text: "You fly this spacecraft by hand" };
  if (state === undefined) return null;
  if (!state.known) return { kind: "text", text: "Last Automatic Pass unknown · Retrying." };
  const { last } = state;
  if (last === null) return { kind: "text", text: "No Automatic Pass yet" };
  return {
    kind: "last",
    station: last.station?.toUpperCase() ?? "A STATION",
    time: new Date(last.atMs).toISOString().slice(11, 16),
    ended: howItEnded(last),
  };
}
