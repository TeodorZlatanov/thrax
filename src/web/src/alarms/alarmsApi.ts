/** The Yamcs processors that raise alarms: live Telemetry, and the Onboard store's Dumps. */
export type AlarmProcessor = "realtime" | "dump";

/** WARN is Yamcs's WARNING and ALARM its CRITICAL; Thrax uses no other levels. */
export type AlarmLevel = "WARN" | "ALARM";

/** The limit a value crossed: below a lower bound or above an upper one. */
export type CrossedLimit = { side: "below" | "above"; bound: number };

/** One active alarm, as Yamcs's alarm server holds it. */
export type Alarm = {
  processor: AlarmProcessor;
  /** "/BALKAN2/BAT_SOC" for a parameter. */
  name: string;
  /** Yamcs's number for this alarm on its parameter; with the name, it says which alarm. */
  seqNum: number;
  level: AlarmLevel;
  /** When it was raised: the generation time of the sample that raised it. */
  triggeredAt: string;
  /** When the sample that raised it reached Yamcs. */
  receivedAt: string;
  /** The value that raised it, as a number or an enumeration's label. */
  value: number | string;
  /** Null for an enumeration alarm, which crosses no bound. */
  limit: CrossedLimit | null;
  /** Whether the newest value is still outside its limits. */
  outOfLimits: boolean;
  acknowledged: boolean;
};

/** The processor's active alarms. */
export function alarmsUrl(processor: AlarmProcessor): string {
  return `/yamcs/api/processors/thrax/${processor}/alarms`;
}

type YamcsValue = {
  type?: unknown;
  doubleValue?: unknown;
  floatValue?: unknown;
  stringValue?: unknown;
  uint32Value?: unknown;
  sint32Value?: unknown;
};

type YamcsParameterValue = {
  engValue?: YamcsValue;
  generationTime?: unknown;
  acquisitionTime?: unknown;
  rangeCondition?: unknown;
  alarmRange?: Record<string, unknown>[];
};

type YamcsAlarm = {
  type?: unknown;
  id?: { name?: unknown; namespace?: unknown };
  seqNum?: unknown;
  severity?: unknown;
  triggerTime?: unknown;
  processOK?: unknown;
  acknowledged?: unknown;
  parameterDetail?: { triggerValue?: YamcsParameterValue };
};

function isTime(value: unknown): value is string {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}

function levelOf(severity: unknown): AlarmLevel {
  if (severity === "WARNING") return "WARN";
  if (severity === "CRITICAL") return "ALARM";
  throw new Error(`An alarm has a level Thrax doesn't use: ${String(severity)}`);
}

function valueOf(value: YamcsValue | undefined): number | string {
  for (const key of ["doubleValue", "floatValue", "uint32Value", "sint32Value"] as const) {
    if (typeof value?.[key] === "number") return value[key];
  }
  if (typeof value?.stringValue === "string") return value.stringValue;
  throw new Error("An alarm has no value");
}

function numberOf(...candidates: unknown[]): number | null {
  const found = candidates.find((candidate) => typeof candidate === "number");
  return typeof found === "number" ? found : null;
}

/** The bound the trigger value crossed, at the level it was raised at. */
function limitOf(trigger: YamcsParameterValue, severity: unknown): CrossedLimit | null {
  const range = trigger.alarmRange?.find((each) => each.level === severity);
  if (range === undefined) return null;
  if (trigger.rangeCondition === "LOW") {
    const bound = numberOf(range.minInclusive, range.minExclusive);
    return bound === null ? null : { side: "below", bound };
  }
  if (trigger.rangeCondition === "HIGH") {
    const bound = numberOf(range.maxInclusive, range.maxExclusive);
    return bound === null ? null : { side: "above", bound };
  }
  return null;
}

function alarmOf(raw: YamcsAlarm, processor: AlarmProcessor): Alarm {
  const trigger = raw.parameterDetail?.triggerValue;
  const { name, namespace } = raw.id ?? {};
  if (
    raw.type !== "PARAMETER" ||
    typeof name !== "string" ||
    typeof raw.seqNum !== "number" ||
    !isTime(raw.triggerTime) ||
    trigger === undefined ||
    !isTime(trigger.acquisitionTime)
  ) {
    throw new Error("Not a Yamcs parameter alarm");
  }
  return {
    processor,
    // The active list splits the namespace off; the archive gives the name whole.
    name: typeof namespace === "string" ? `${namespace}/${name}` : name,
    seqNum: raw.seqNum,
    level: levelOf(raw.severity),
    triggeredAt: raw.triggerTime,
    receivedAt: trigger.acquisitionTime,
    value: valueOf(trigger.engValue),
    limit: limitOf(trigger, raw.severity),
    outOfLimits: raw.processOK !== true,
    acknowledged: raw.acknowledged === true,
  };
}

/** Check a processor's answer to an active alarms read; Yamcs leaves `alarms` out when empty. */
export function parseAlarms(body: unknown, processor: AlarmProcessor): Alarm[] {
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    throw new Error("Not an alarms answer");
  }
  const alarms = (body as { alarms?: unknown }).alarms ?? [];
  if (!Array.isArray(alarms)) throw new Error("Not an alarms answer");
  return alarms.map((alarm: YamcsAlarm) => alarmOf(alarm, processor));
}

/** `parseAlarms` for the realtime processor, stable for `usePoll`. */
export function parseRealtimeAlarms(body: unknown): Alarm[] {
  return parseAlarms(body, "realtime");
}

/** `parseAlarms` for the dump processor, stable for `usePoll`. */
export function parseDumpAlarms(body: unknown): Alarm[] {
  return parseAlarms(body, "dump");
}

/**
 * Acknowledge `alarm` on the processor that holds it, with the Operator's comment if they gave
 * one. Rejects with the line S9 and the notice show.
 */
export async function acknowledgeAlarm(alarm: Alarm, comment: string): Promise<void> {
  const trimmed = comment.trim();
  const response = await fetch(
    `${alarmsUrl(alarm.processor)}${alarm.name}/${alarm.seqNum}:acknowledge`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(trimmed ? { comment: trimmed } : {}),
    },
  ).catch(() => null);
  if (!response?.ok) throw new Error("Couldn't reach Yamcs. Try again.");
}
