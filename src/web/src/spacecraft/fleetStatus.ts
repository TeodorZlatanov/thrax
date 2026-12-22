import { type ActiveAlarms, alarmsOf } from "../alarms/useAlarms";
import { alarmCount } from "../alarms/alarmsView";
import type { Spacecraft } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { parsePasses, type PassesAnswer } from "../passes/passesApi";
import { usablePasses } from "../passes/passGreying";
import { formatCountdown, nextPass, passesInProgress } from "../passes/passTimes";
import { type KeyedAnswer, type KeyedRequest, usePollEach } from "../polling/usePollEach";
import { isRecord } from "../telemetry/yamcsApi";

const VALUES_POLL_MS = 10_000;
const PASSES_POLL_MS = 15_000;

/** A parameter's newest value as Yamcs holds it, or null before any was received. */
export type NewestValue = { value: number | string | null };

/** Check Yamcs's answer to one parameter's newest realtime value. */
export function parseNewestValue(body: unknown): NewestValue {
  if (!isRecord(body)) throw new Error("Not a parameter value");
  if (body.engValue === undefined) return { value: null };
  if (!isRecord(body.engValue)) throw new Error("Not a parameter value");
  const { stringValue, doubleValue, floatValue } = body.engValue;
  for (const value of [stringValue, doubleValue, floatValue]) {
    if (typeof value === "string" || typeof value === "number") return { value };
  }
  return { value: null };
}

/** One spacecraft at a glance, for the selector, S8's Fleet card and S17. */
export type SpacecraftStatus = {
  /** "NOMINAL" or "SAFE", as last heard; null before any Telemetry. */
  mode: string | null;
  /** "86 %", as last heard; null before any Telemetry. */
  battery: string | null;
  /** "Svalbard in 0:24:10", "Svalbard now", or why there is none. */
  nextPass: string;
  /** Its unacknowledged alarms; null while they aren't known. */
  alarms: { count: number; tone: "alarm" | "warning" } | { count: 0 } | null;
};

function valueOf(answers: readonly KeyedAnswer<NewestValue>[] | null, key: string) {
  return answers?.find((each) => each.key === key)?.answer.value ?? null;
}

function nextPassText(
  answer: PassesAnswer | undefined,
  stations: readonly GroundStation[],
  nowMs: number,
): string {
  if (answer === undefined || answer.kind === "computing") return "Predicting passes";
  if (answer.kind === "no_orbit_data") return "No orbit data yet";
  const usable = usablePasses(answer.passes, { emulatorLost: false });
  const nameOf = (id: string) => stations.find((station) => station.id === id)?.name ?? id;
  const [current] = passesInProgress(usable, nowMs);
  if (current) return `${nameOf(current.station_id)} now`;
  const next = nextPass(usable, nowMs);
  return next
    ? `${nameOf(next.station_id)} in ${formatCountdown(Date.parse(next.aos) - nowMs)}`
    : "No passes in the next 24 hours";
}

const newestValueUrl = (spacecraft: Spacecraft, name: string) =>
  `/yamcs/api/processors/${spacecraft.yamcsInstance}/realtime/parameters/BALKAN2/${name}`;

/** Each spacecraft's Mode as last heard, by catalogue number, while `wanted`. */
export function useModes(
  spacecraft: readonly Spacecraft[],
  wanted: boolean,
): ReadonlyMap<number, string> {
  const modes = usePollEach(
    (wanted ? spacecraft : []).map((each) => ({
      key: String(each.noradId),
      url: newestValueUrl(each, "OBC_MODE"),
    })),
    VALUES_POLL_MS,
    parseNewestValue,
    { partial: true },
  );
  return new Map(
    modes.latest?.flatMap(({ key, answer }): [number, string][] =>
      typeof answer.value === "string" ? [[Number(key), answer.value]] : [],
    ),
  );
}

/**
 * Each of `spacecraft` at a glance, by catalogue number, while `wanted`: its Mode and battery as
 * last heard, its next Pass, and how many of `active` alarms are its own.
 */
export function useFleetStatus(
  spacecraft: readonly Spacecraft[],
  active: ActiveAlarms,
  stations: readonly GroundStation[],
  nowMs: number,
  wanted = true,
): ReadonlyMap<number, SpacecraftStatus> {
  const asked = wanted ? spacecraft : [];
  const values = usePollEach(
    asked.flatMap((each): KeyedRequest[] =>
      ["OBC_MODE", "BAT_SOC"].map((name) => ({
        key: `${each.noradId} ${name}`,
        url: newestValueUrl(each, name),
      })),
    ),
    VALUES_POLL_MS,
    parseNewestValue,
    { partial: true },
  );
  const passes = usePollEach(
    asked.map((each) => ({
      key: String(each.noradId),
      url: `${spacecraftAddresses(each).flightDynamics}/passes`,
    })),
    PASSES_POLL_MS,
    parsePasses,
    { partial: true },
  );
  return new Map(
    spacecraft.map((each): [number, SpacecraftStatus] => {
      const alarms = alarmsOf(active, each.mission);
      const mode = valueOf(values.latest, `${each.noradId} OBC_MODE`);
      const battery = valueOf(values.latest, `${each.noradId} BAT_SOC`);
      return [
        each.noradId,
        {
          mode: typeof mode === "string" ? mode : null,
          battery: typeof battery === "number" ? `${Math.round(battery)} %` : null,
          nextPass: nextPassText(
            passes.latest?.find((found) => found.key === String(each.noradId))?.answer,
            stations,
            nowMs,
          ),
          alarms: alarms === null ? null : (alarmCount(alarms) ?? { count: 0 }),
        },
      ];
    }),
  );
}

/** A Mode chip's tone, the same wherever a spacecraft's Mode is shown; plain before any Telemetry. */
export function modeTone(mode: string | null | undefined): "nominal" | "warning" | "" {
  if (!mode) return "";
  return mode === "SAFE" ? "warning" : "nominal";
}

/** "2 alarms", "No alarms", or that Yamcs hasn't said. */
export function alarmsText(alarms: SpacecraftStatus["alarms"]): string {
  if (alarms === null) return "Alarms not known";
  if (alarms.count === 0) return "No alarms";
  return alarms.count === 1 ? "1 alarm" : `${alarms.count} alarms`;
}
