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

/** Check the answer to Yamcs's batch get; a parameter Yamcs has no value for is left out. */
export function parseBatchGet(body: unknown): TelemetrySnapshot {
  if (!isRecord(body)) throw new Error("Not a batch get answer");
  const values = body.value ?? [];
  if (!Array.isArray(values)) throw new Error("The batch get answer has no list of values");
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
