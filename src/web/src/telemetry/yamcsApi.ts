import type { MissionAddresses } from "../mission/missionAddresses";
import type { PlotLimit } from "./plotModel";

/** Whether a value is within its limits, as the chip shows it; "none" for no limits. */
export type LimitState = "ok" | "warn" | "alarm" | "none";

/** One side or both of a limit band. */
export type LimitRange = { min?: number; max?: number };

/** The latest value of one Telemetry parameter, as Yamcs decoded and checked it. */
export type TelemetryValue = {
  value: number | string;
  /** An enumerated value's number, which the plot draws; absent for other values. */
  stateNumber?: number;
  generationMs: number;
  limit: LimitState;
  warning: LimitRange | null;
  alarm: LimitRange | null;
};

/** The latest value of each parameter that has one, by its name under /BALKAN2. */
export type TelemetrySnapshot = Record<string, TelemetryValue>;

/** Yamcs's monitoring result as a chip: WATCH and WARNING are WARN, anything worse is ALARM. */
export function limitState(monitoringResult: unknown): LimitState {
  switch (monitoringResult) {
    case "IN_LIMITS":
      return "ok";
    case "WATCH":
    case "WARNING":
      return "warn";
    case "DISTRESS":
    case "CRITICAL":
    case "SEVERE":
      return "alarm";
    default:
      return "none";
  }
}

/** Whether an untrusted JSON value is an object whose fields can be read. */
export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function engineeringValue(engValue: unknown): number | string {
  if (!isRecord(engValue)) throw new Error("A value has no engineering value");
  for (const key of ["stringValue", "doubleValue", "floatValue", "uint32Value", "sint32Value"]) {
    const value = engValue[key];
    if (typeof value === "string" && key === "stringValue") return value;
    if (typeof value === "number") return value;
  }
  for (const key of ["uint64Value", "sint64Value"]) {
    if (typeof engValue[key] === "string") return Number(engValue[key]);
  }
  throw new Error(`Unexpected value type ${String(engValue.type)}`);
}

/**
 * The raw number behind a state such as NOMINAL, which the plot draws, or null for a value that
 * isn't a state. Yamcs gives an enumerated value as a string, typed ENUMERATED live and STRING
 * in the archive, so the number comes from the raw value.
 */
export function stateNumber(entry: Record<string, unknown>): number | null {
  const { engValue, rawValue } = entry;
  if (!isRecord(engValue) || typeof engValue.stringValue !== "string") return null;
  if (!isRecord(rawValue)) return null;
  for (const key of ["uint32Value", "sint32Value", "uint64Value", "sint64Value"]) {
    const number = Number(rawValue[key]);
    if (rawValue[key] !== undefined && Number.isFinite(number)) return number;
  }
  return null;
}

function range(alarmRanges: unknown, level: string): LimitRange | null {
  if (!Array.isArray(alarmRanges)) return null;
  const found = alarmRanges.find((entry) => isRecord(entry) && entry.level === level);
  if (!isRecord(found)) return null;
  const min = found.minInclusive ?? found.minExclusive;
  const max = found.maxInclusive ?? found.maxExclusive;
  return {
    ...(typeof min === "number" ? { min } : {}),
    ...(typeof max === "number" ? { max } : {}),
  };
}

/** Yamcs's batch get of the realtime processor's newest values, read with a POST. */
export function batchGetUrl(addresses: MissionAddresses): string {
  return `/yamcs/api/processors/${addresses.yamcsInstance}/realtime/parameters:batchGet`;
}

/** Check the answer to Yamcs's batch get; a parameter Yamcs has no value for is left out. */
export function parseBatchGet(body: unknown): TelemetrySnapshot {
  if (!isRecord(body)) throw new Error("Not a batch get answer");
  const values = body.value ?? [];
  if (!Array.isArray(values)) throw new Error("The batch get answer has no list of values");
  return parseValues(values);
}

/** Check a list of Yamcs's parameter values; one with no engineering value is left out. */
export function parseValues(values: readonly unknown[]): TelemetrySnapshot {
  const snapshot: TelemetrySnapshot = {};
  for (const entry of values) {
    if (!isRecord(entry) || !isRecord(entry.id) || entry.engValue === undefined) continue;
    const name = String(entry.id.name).replace(/^\/BALKAN2\//, "");
    const generationMs = Date.parse(String(entry.generationTime));
    if (Number.isNaN(generationMs)) throw new Error(`${name} has no generation time`);
    const state = stateNumber(entry);
    snapshot[name] = {
      value: engineeringValue(entry.engValue),
      ...(state === null ? {} : { stateNumber: state }),
      generationMs,
      limit: limitState(entry.monitoringResult),
      warning: range(entry.alarmRange, "WARNING"),
      alarm: range(entry.alarmRange, "CRITICAL"),
    };
  }
  return snapshot;
}

/** The feed's values so far, and the numbers it names parameters by. */
export type FeedValues = { names: ReadonlyMap<string, string>; snapshot: TelemetrySnapshot };

/**
 * Read one message of Yamcs's parameter feed onto the values so far. A subscription starts with
 * a mapping from numbers to names, beside every value in Yamcs's cache, or none; each later
 * message holds only what a packet brought.
 */
export function readFeedValues(
  previous: FeedValues | null,
  data: unknown,
): { values: FeedValues; started: boolean } {
  if (!isRecord(data)) throw new Error("Not a message of parameter values");
  const started = isRecord(data.mapping);
  const names = isRecord(data.mapping)
    ? new Map(
        Object.entries(data.mapping).flatMap(([id, named]) =>
          isRecord(named) ? [[id, String(named.name)] as const] : [],
        ),
      )
    : previous?.names;
  if (names === undefined) throw new Error("Parameter values came before their names");
  const entries = data.values ?? [];
  if (!Array.isArray(entries)) throw new Error("The feed's message has no list of values");
  const snapshot = parseValues(
    entries.map((entry: unknown) =>
      isRecord(entry) ? { ...entry, id: { name: names.get(String(entry.numericId)) } } : entry,
    ),
  );
  return {
    values: { names, snapshot: started ? snapshot : { ...previous?.snapshot, ...snapshot } },
    started,
  };
}

function limitBound(range: Record<string, unknown>, keys: readonly string[]): number | null {
  for (const key of keys) {
    const bound = range[key];
    if (bound === undefined) continue;
    if (typeof bound !== "number" || !Number.isFinite(bound)) {
      throw new Error(`A limit's ${key} isn't a number`);
    }
    return bound;
  }
  return null;
}

/**
 * Check Yamcs's spacecraft database answer for one parameter (`GET /api/mdb/{instance}/
 * parameters/{name}`) and return its default alarm ranges as lines: one per bound, WATCH and
 * WARNING as WARN, anything worse as ALARM, as the limit chips name them. A parameter with no
 * default alarm, such as an enumerated one, has none.
 */
export function parseParameterLimits(body: unknown, name: string): PlotLimit[] {
  if (!isRecord(body) || body.qualifiedName !== `/BALKAN2/${name}`) {
    throw new Error(`Not the spacecraft database's answer for ${name}`);
  }
  if (!isRecord(body.type)) throw new Error(`${name} has no type in the spacecraft database`);
  const { defaultAlarm } = body.type;
  if (defaultAlarm === undefined) return [];
  if (!isRecord(defaultAlarm)) throw new Error(`${name}'s default alarm isn't an object`);
  const ranges = defaultAlarm.staticAlarmRanges ?? [];
  if (!Array.isArray(ranges)) throw new Error(`${name}'s alarm ranges aren't a list`);
  return ranges.flatMap((range): PlotLimit[] => {
    if (!isRecord(range)) throw new Error(`One of ${name}'s alarm ranges isn't an object`);
    const level = limitState(range.level);
    if (level !== "warn" && level !== "alarm") {
      throw new Error(`${name} has an alarm range at an unknown level ${String(range.level)}`);
    }
    const min = limitBound(range, ["minInclusive", "minExclusive"]);
    const max = limitBound(range, ["maxInclusive", "maxExclusive"]);
    if (min === null && max === null) throw new Error(`One of ${name}'s alarm ranges has no bound`);
    return [min, max].filter((bound) => bound !== null).map((value) => ({ level, value }));
  });
}
