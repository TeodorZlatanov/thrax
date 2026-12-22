import { type Poll, isLost, usePoll } from "../polling/usePoll";
import { isRecord } from "../telemetry/yamcsApi";

/** Where ops answers when each flying spacecraft's ground-contact watchdog runs out. */
const WATCHDOGS_URL = "/api/ops/watchdogs";

const WATCHDOGS_POLL_MS = 30_000;
const MINUTE_MS = 60_000;

/** Less than this left is a warning: still enough for several Passes. */
const WARNING_UNDER_MS = 12 * 60 * MINUTE_MS;

/** When a spacecraft's watchdog runs out, as ops works it out from its Commands. */
export type WatchdogState = {
  /** False when ops couldn't read the spacecraft's Yamcs, or ops itself isn't answering. */
  known: boolean;
  /** Null when it isn't known, or has already run out. */
  runsOutAtMs: number | null;
};

/** What a card says of the watchdog. */
export type WatchdogLine =
  | { kind: "running"; left: string; at: string; tone: "" | "warning" }
  | { kind: "text"; text: string; tone: "" | "warning" };

/** Check ops's answer: each flying spacecraft's watchdog, by its mission; throws on a bad shape. */
export function parseWatchdogs(body: unknown): Map<string, WatchdogState> {
  if (!Array.isArray(body)) throw new Error("ops sent an unexpected watchdogs answer");
  return new Map(
    body.map((each: unknown) => {
      if (!isRecord(each) || typeof each.mission !== "string" || typeof each.known !== "boolean") {
        throw new Error("ops sent an unexpected watchdog");
      }
      const at = each.runs_out_at;
      const runsOutAtMs = typeof at === "string" ? Date.parse(at) : null;
      if ((at !== null && runsOutAtMs === null) || Number.isNaN(runsOutAtMs)) {
        throw new Error("ops sent an unexpected watchdog time");
      }
      return [each.mission, { known: each.known, runsOutAtMs }];
    }),
  );
}

function leftText(ms: number): string {
  const minutes = Math.floor(ms / MINUTE_MS);
  const hours = Math.floor(minutes / 60);
  return hours === 0 ? `${minutes} min` : `${hours} h ${minutes % 60} min`;
}

function atText(ms: number): string {
  const at = new Date(ms);
  const month = at.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${at.getUTCDate()} ${month} ${at.toISOString().slice(11, 16)} UTC`;
}

/**
 * What a card says of a watchdog, with the Mode last heard. Null before ops has answered for the
 * spacecraft.
 */
export function watchdogLine(
  state: WatchdogState | undefined,
  mode: string | null,
  nowMs: number,
): WatchdogLine | null {
  if (state === undefined) return null;
  if (!state.known) return { kind: "text", text: "Not known · Retrying.", tone: "" };
  // In safe mode the watchdog has nothing left to do, however long ago the last Command was.
  if (mode === "SAFE") return { kind: "text", text: "In safe mode", tone: "" };
  const { runsOutAtMs } = state;
  if (runsOutAtMs === null || runsOutAtMs <= nowMs) {
    return { kind: "text", text: "Ran out · expect SAFE at the next Pass", tone: "warning" };
  }
  const leftMs = runsOutAtMs - nowMs;
  return {
    kind: "running",
    left: leftText(leftMs),
    at: atText(runsOutAtMs),
    tone: leftMs < WARNING_UNDER_MS ? "warning" : "",
  };
}

/**
 * Each flying spacecraft's watchdog, by its mission, while `wanted`; undefined before ops has
 * answered for it. A change of `refreshKey` asks again at once.
 */
export function useWatchdogs(
  wanted: boolean,
  refreshKey: string,
): (mission: string) => WatchdogState | undefined {
  const poll: Poll<Map<string, WatchdogState>> = usePoll(
    wanted ? WATCHDOGS_URL : null,
    WATCHDOGS_POLL_MS,
    parseWatchdogs,
    { refreshKey },
  );
  return (mission) =>
    isLost(poll) ? { known: false, runsOutAtMs: null } : poll.latest?.get(mission);
}
