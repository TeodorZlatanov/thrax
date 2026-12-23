import { type MissionAddresses, opsMissionUrl } from "../mission/missionAddresses";
import type { YamcsInstance, YamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { askThrax } from "../session/askThrax";

/** The Yamcs processors that raise alarms: live Telemetry, and the Onboard store's Dumps. */
export type AlarmProcessor = "realtime" | "dump";

/** WARN is Yamcs's WARNING and ALARM its CRITICAL; Thrax uses no other levels. */
export type AlarmLevel = "WARN" | "ALARM";

/** The limit a value crossed: below a lower bound or above an upper one. */
export type CrossedLimit = { side: "below" | "above"; bound: number };

/** One active alarm, as Yamcs's alarm server holds it. */
export type Alarm = {
  processor: AlarmProcessor;
  /** A Telemetry parameter out of limits, or an event the ops service posted. */
  kind: "parameter" | "event";
  /** "/BALKAN2/BAT_SOC" for a parameter, "/yamcs/event/ops/stations-offline" for an event. */
  name: string;
  /** Yamcs's number for this alarm on its parameter; with the name, it says which alarm. */
  seqNum: number;
  level: AlarmLevel;
  /** When it was raised: the generation time of the sample that raised it. */
  triggeredAt: string;
  /** When the sample that raised it reached Yamcs. */
  receivedAt: string;
  /** The value that raised it, as a number or an enumeration's label; an event's message. */
  value: number | string;
  /** Null for an enumeration alarm or an event, which cross no bound. */
  limit: CrossedLimit | null;
  /** Whether the newest value is still outside its limits. */
  outOfLimits: boolean;
  acknowledged: boolean;
  /** When a shelve ends; null while it isn't shelved. */
  shelvedUntil: string | null;
};

/** An alarm that is over, as Yamcs's archive keeps it: acknowledged and back in limits. */
export type PastAlarm = {
  kind: Alarm["kind"];
  name: string;
  seqNum: number;
  level: AlarmLevel;
  triggeredAt: string;
  receivedAt: string;
  value: number | string;
  acknowledgedAt: string | null;
  comment: string | null;
  clearedAt: string;
};

/** The processor's active alarms. */
export function alarmsUrl({ yamcsInstance }: YamcsInstance, processor: AlarmProcessor): string {
  return `/yamcs/api/processors/${yamcsInstance}/${processor}/alarms`;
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
  /** Why a message was sent, such as "TRIGGERED" or "CLEARED". */
  notificationType?: unknown;
  id?: { name?: unknown; namespace?: unknown };
  seqNum?: unknown;
  severity?: unknown;
  triggerTime?: unknown;
  processOK?: unknown;
  acknowledged?: unknown;
  shelveInfo?: { shelveExpiration?: unknown };
  acknowledgeInfo?: { acknowledgeTime?: unknown; acknowledgeMessage?: unknown };
  clearInfo?: { clearTime?: unknown };
  parameterDetail?: { triggerValue?: YamcsParameterValue };
  eventDetail?: { triggerEvent?: { message?: unknown; receptionTime?: unknown } };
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

function eventAlarmOf(raw: YamcsAlarm, processor: AlarmProcessor): Alarm {
  const trigger = raw.eventDetail?.triggerEvent;
  const { name, namespace } = raw.id ?? {};
  if (
    typeof name !== "string" ||
    typeof namespace !== "string" ||
    typeof raw.seqNum !== "number" ||
    !isTime(raw.triggerTime) ||
    typeof trigger?.message !== "string" ||
    !isTime(trigger.receptionTime)
  ) {
    throw new Error("Not a Yamcs event alarm");
  }
  return {
    processor,
    kind: "event",
    name: `${namespace}/${name}`,
    seqNum: raw.seqNum,
    level: levelOf(raw.severity),
    triggeredAt: raw.triggerTime,
    receivedAt: trigger.receptionTime,
    value: trigger.message,
    limit: null,
    outOfLimits: raw.processOK !== true,
    acknowledged: raw.acknowledged === true,
    shelvedUntil: isTime(raw.shelveInfo?.shelveExpiration) ? raw.shelveInfo.shelveExpiration : null,
  };
}

function alarmOf(raw: YamcsAlarm, processor: AlarmProcessor): Alarm {
  if (raw.type === "EVENT") return eventAlarmOf(raw, processor);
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
    kind: "parameter",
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
    shelvedUntil: isTime(raw.shelveInfo?.shelveExpiration) ? raw.shelveInfo.shelveExpiration : null,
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

/**
 * The active alarms after one message of Yamcs's `alarms` subscription, which carries the whole
 * alarm. Every open alarm is sent again with each packet, most often with nothing new to show.
 */
function withAlarm(alarms: Alarm[], data: unknown, processor: AlarmProcessor): Alarm[] {
  if (typeof data !== "object" || data === null) throw new Error("Not an alarm message");
  const alarm = alarmOf(data as YamcsAlarm, processor);
  const at = alarms.findIndex((each) => each.name === alarm.name && each.seqNum === alarm.seqNum);
  if ((data as YamcsAlarm).notificationType === "CLEARED") {
    return at === -1 ? alarms : alarms.toSpliced(at, 1);
  }
  if (at === -1) return [...alarms, alarm];
  return JSON.stringify(alarms[at]) === JSON.stringify(alarm) ? alarms : alarms.with(at, alarm);
}

function activeAlarms(processor: AlarmProcessor): YamcsRecord<Alarm[]> {
  return {
    url: (instance) => alarmsUrl(instance, processor),
    parse: (body) => parseAlarms(body, processor),
    // Yamcs closes the whole socket on an option it doesn't know, such as `detail`.
    subscription: ({ yamcsInstance }) => ({
      topic: "alarms",
      options: { instance: yamcsInstance, processor },
    }),
    change: (alarms, data) => withAlarm(alarms, data, processor),
  };
}

/** The active alarms live Telemetry and the ops events raised. */
export const REALTIME_ALARMS = activeAlarms("realtime");

/** The active alarms raised by what a Dump brought down. */
export const DUMP_ALARMS = activeAlarms("dump");

/**
 * The archived alarms raised in the 7 days to `nowMs`, newest first, for S9's history. The start
 * is kept to the hour so the address seldom changes.
 */
export function pastAlarmsUrl(addresses: MissionAddresses, nowMs: number): string {
  const start = new Date(Math.floor(nowMs / 3_600_000) * 3_600_000 - 7 * 86_400_000).toISOString();
  const query = new URLSearchParams({ start, order: "desc", limit: "200" });
  return `/yamcs/api/archive/${addresses.yamcsInstance}/alarms?${query.toString()}`;
}

/** Check the archive's answer, keeping the alarms that are over (Yamcs has cleared them). */
export function parsePastAlarms(body: unknown): PastAlarm[] {
  if (typeof body !== "object" || body === null || Array.isArray(body)) {
    throw new Error("Not an alarms answer");
  }
  const alarms = (body as { alarms?: unknown }).alarms ?? [];
  if (!Array.isArray(alarms)) throw new Error("Not an alarms answer");
  return alarms.flatMap((raw: YamcsAlarm) => {
    const clearedAt = raw.clearInfo?.clearTime;
    // Yamcs writes year 1 as the clear time of an acknowledged alarm still out of limits.
    if (!isTime(clearedAt) || Date.parse(clearedAt) < 0) return [];
    // The archive has no processor; parsing it as live still checks every field.
    const alarm = alarmOf(raw, "realtime");
    const acknowledgedAt = raw.acknowledgeInfo?.acknowledgeTime;
    const comment = raw.acknowledgeInfo?.acknowledgeMessage;
    return [
      {
        kind: alarm.kind,
        name: alarm.name,
        seqNum: alarm.seqNum,
        level: alarm.level,
        triggeredAt: alarm.triggeredAt,
        receivedAt: alarm.receivedAt,
        value: alarm.value,
        acknowledgedAt: isTime(acknowledgedAt) ? acknowledgedAt : null,
        comment: typeof comment === "string" && comment !== "" ? comment : null,
        clearedAt,
      },
    ];
  });
}

async function changeAlarm(
  addresses: MissionAddresses,
  alarm: Alarm,
  action: "acknowledge" | "shelve" | "unshelve",
  settings: { comment?: string; duration_ms?: number } = {},
): Promise<void> {
  const { processor, name, seqNum } = alarm;
  const response = await askThrax(opsMissionUrl(addresses, `/api/ops/alarms/${action}`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ processor, name, seq_num: seqNum, ...settings }),
  }).catch(() => null);
  if (!response?.ok) throw new Error("Couldn't reach Yamcs. Try again.");
}

/** Shelve `alarm` for `durationMs`: it raises no notice until then. Rejects as acknowledge does. */
export function shelveAlarm(
  addresses: MissionAddresses,
  alarm: Alarm,
  durationMs: number,
): Promise<void> {
  return changeAlarm(addresses, alarm, "shelve", { duration_ms: Math.round(durationMs) });
}

/** Take a shelve back before it ends. Rejects as acknowledge does. */
export function unshelveAlarm(addresses: MissionAddresses, alarm: Alarm): Promise<void> {
  return changeAlarm(addresses, alarm, "unshelve");
}

/**
 * Acknowledge `alarm` on the processor that holds it, with the Operator's comment if they gave
 * one. Rejects with the line S9 and the notice show.
 */
export function acknowledgeAlarm(
  addresses: MissionAddresses,
  alarm: Alarm,
  comment: string,
): Promise<void> {
  const trimmed = comment.trim();
  return changeAlarm(addresses, alarm, "acknowledge", trimmed ? { comment: trimmed } : {});
}
