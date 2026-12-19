import { formatUntil, usablePasses } from "../passes/passGreying";
import type { PassesAnswer } from "../passes/passesApi";
import { nextPass } from "../passes/passTimes";
import { PARAMETERS } from "../telemetry/parameters";
import { formatValue } from "../telemetry/telemetryView";
import type { Alarm, AlarmLevel, CrossedLimit, PastAlarm } from "./alarmsApi";
import type { MissionAlarm } from "./useAlarms";

/** An alarm's state, as its chip says it. */
export type AlarmState = "UNACKNOWLEDGED" | "ACKNOWLEDGED" | "SHELVED";

const DUMPED_AFTER_MS = 60_000;
const HOUR_MS = 3_600_000;

/** One row of S9's open alarms card. */
export type AlarmRow = {
  key: string;
  /** Whose alarm it is. */
  mission: string;
  level: AlarmLevel;
  /** The parameter's name in the XTCE, "BAT_SOC", or the event's message. */
  subject: string;
  /** The parameter S3 plots from this row; null for an event. */
  plot: string | null;
  /** "10.0 %", or an enumeration's label; empty for an event, whose message says it all. */
  value: string;
  /** "below 20 %"; null for an enumeration alarm. */
  limit: string | null;
  /** UTC, "14:02:11", with the day before it when it isn't today's: the sample's own time. */
  raised: string;
  /** Raised from a sample that came down in a Dump, not live. */
  dumped: boolean;
  state: AlarmState;
  /** "until 15:04 UTC" on a shelved alarm; null otherwise. */
  shelvedUntil: string | null;
  outOfLimits: boolean;
  /** "Out of limits" or "Back in limits"; an event is "Still raised" or "Back to normal". */
  now: string;
};

/** One row of S9's history card: an alarm that is over. */
export type PastAlarmRow = {
  key: string;
  level: AlarmLevel;
  subject: string;
  value: string;
  raised: string;
  dumped: boolean;
  /** When it was acknowledged, or null when Yamcs cleared it without one. */
  acknowledged: string | null;
  cleared: string;
  comment: string | null;
};

/** One of the Shelve menu's choices; a null duration can't be chosen now. */
export type ShelveChoice = { label: string; durationMs: number | null };

/** What the alarm notice shows: the newest alarm waiting, and how many others wait. */
export type AlarmNoticeView = {
  alarm: MissionAlarm;
  subject: string;
  /** "18.2 % · below 20 %": the value and the limit it crossed; empty for an event. */
  reading: string;
  /** "Seen in a Dump, at 03:12 UTC" for a dumped sample; null for a live one. */
  dumped: string | null;
  more: number;
};

/** The alarm count in the top bar: hidden at zero, red if any waiting alarm is ALARM. */
export type AlarmCount = { count: number; tone: "alarm" | "warning" } | null;

const LEVEL_ORDER: Record<AlarmLevel, number> = { ALARM: 0, WARN: 1 };

function parameterOf(name: string): string {
  return name.split("/").at(-1) ?? name;
}

/** What a row or the notice calls an alarm, and the value it shows beside that. */
function describe(alarm: Pick<Alarm, "kind" | "name" | "value">): {
  subject: string;
  value: string;
} {
  if (alarm.kind === "event") return { subject: String(alarm.value), value: "" };
  const parameter = parameterOf(alarm.name);
  const { unit, decimals } = unitOf(parameter);
  return {
    subject: parameter,
    value: formatValue({ value: alarm.value }, decimals, unit, parameter),
  };
}

function unitOf(parameter: string): { unit: string; decimals: number } {
  const info = PARAMETERS.find((each) => each.name === parameter);
  return { unit: info?.unit ?? "", decimals: info?.decimals ?? 2 };
}

/** The limit a value crossed in words: "below 20 %", "above 45 °C". */
export function limitText(limit: CrossedLimit, parameter: string): string {
  const { unit } = unitOf(parameter);
  // A bound is written as the XTCE gives it, without the value's decimals: 20, not 20.0.
  const bound = String(limit.bound);
  if (unit === "°") return `${limit.side} ${bound}°`;
  return unit ? `${limit.side} ${bound} ${unit}` : `${limit.side} ${bound}`;
}

/** A UTC time, "14:02:11", with its day before it when it isn't the same UTC day as `nowMs`. */
export function raisedText(atIso: string, nowMs: number): string {
  const at = new Date(atIso).toISOString();
  const today = new Date(nowMs).toISOString().slice(0, 10);
  const time = at.slice(11, 19);
  return at.slice(0, 10) === today ? time : `${at.slice(0, 10)} ${time}`;
}

/** Worst first, then newest: the order of S9's open card. */
export function byUrgency<T extends Alarm>(alarms: readonly T[]): T[] {
  return [...alarms].sort(
    (a, b) =>
      LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level] ||
      Date.parse(b.triggeredAt) - Date.parse(a.triggeredAt),
  );
}

function stateOf(alarm: Alarm): AlarmState {
  if (alarm.shelvedUntil !== null) return "SHELVED";
  return alarm.acknowledged ? "ACKNOWLEDGED" : "UNACKNOWLEDGED";
}

/** Alarms that wait for the Operator: neither acknowledged nor shelved. */
function waitingOf<T extends Alarm>(alarms: readonly T[]): T[] {
  return alarms.filter((alarm) => !alarm.acknowledged && alarm.shelvedUntil === null);
}

/** Which alarm a row or the notice is: whose, its processor, parameter and Yamcs's number. */
export function alarmKey(alarm: MissionAlarm): string {
  return `${alarm.mission}:${alarm.processor}:${alarm.name}:${alarm.seqNum}`;
}

/** The open card's rows. Yamcs's active list is exactly what the card holds. */
export function alarmRows(alarms: readonly MissionAlarm[], nowMs: number): AlarmRow[] {
  return byUrgency(alarms).map((alarm) => {
    const { subject, value } = describe(alarm);
    return {
      key: alarmKey(alarm),
      mission: alarm.mission,
      level: alarm.level,
      subject,
      plot: alarm.kind === "parameter" ? subject : null,
      value,
      limit: alarm.limit && limitText(alarm.limit, subject),
      raised: raisedText(alarm.triggeredAt, nowMs),
      dumped: alarm.processor === "dump",
      state: stateOf(alarm),
      shelvedUntil: alarm.shelvedUntil && `until ${formatUntil(alarm.shelvedUntil, nowMs)}`,
      outOfLimits: alarm.outOfLimits,
      now: nowText(alarm),
    };
  });
}

function nowText(alarm: Alarm): string {
  if (alarm.kind === "event") return alarm.outOfLimits ? "Still raised" : "Back to normal";
  return alarm.outOfLimits ? "Out of limits" : "Back in limits";
}

/** The top bar's count of unacknowledged alarms and its colour. */
export function alarmCount(alarms: readonly Alarm[]): AlarmCount {
  const waiting = waitingOf(alarms);
  if (waiting.length === 0) return null;
  return {
    count: waiting.length,
    tone: waiting.some((alarm) => alarm.level === "ALARM") ? "alarm" : "warning",
  };
}

/** S9's header line: "2 unacknowledged · 1 shelved", or that none waits. */
export function headerLine(alarms: readonly Alarm[]): string {
  const waiting = waitingOf(alarms).length;
  const shelved = alarms.filter((alarm) => alarm.shelvedUntil !== null).length;
  const parts = [
    ...(waiting > 0 ? [`${waiting} unacknowledged`] : []),
    ...(shelved > 0 ? [`${shelved} shelved`] : []),
  ];
  return parts.length === 0 ? "Nothing waits to be acknowledged" : parts.join(" · ");
}

/**
 * The notice's alarm: the newest to arrive of those waiting to be acknowledged, so a Dump's old
 * sample is shown when it comes down, not buried under its own early time.
 */
export function alarmNotice(alarms: readonly MissionAlarm[]): AlarmNoticeView | null {
  const waiting = waitingOf(alarms).sort(
    (a, b) => Date.parse(b.receivedAt) - Date.parse(a.receivedAt),
  );
  const [alarm] = waiting;
  if (alarm === undefined) return null;
  const { subject, value } = describe(alarm);
  const limit = alarm.limit ? ` · ${limitText(alarm.limit, subject)}` : "";
  return {
    alarm,
    subject,
    reading: `${value}${limit}`,
    dumped:
      alarm.processor === "dump"
        ? `Seen in a Dump, at ${new Date(alarm.triggeredAt).toISOString().slice(11, 16)} UTC`
        : null,
    more: waiting.length - 1,
  };
}

/**
 * The Shelve menu: 1 hour, 4 hours, or until the next usable Pass's AOS. That last one can't be
 * chosen while no Pass is predicted.
 */
export function shelveChoices(answer: PassesAnswer | null, nowMs: number): ShelveChoice[] {
  const next =
    answer?.kind === "passes"
      ? nextPass(usablePasses(answer.passes, { emulatorLost: false }), nowMs)
      : null;
  return [
    { label: "1 hour", durationMs: HOUR_MS },
    { label: "4 hours", durationMs: 4 * HOUR_MS },
    { label: "Until the next AOS", durationMs: next && Date.parse(next.aos) - nowMs },
  ];
}

/** The history card's rows, newest first as the archive gives them. */
export function pastAlarmRows(past: readonly PastAlarm[], nowMs: number): PastAlarmRow[] {
  return past.map((alarm) => {
    const { subject, value } = describe(alarm);
    return {
      key: `${alarm.name}:${alarm.triggeredAt}`,
      level: alarm.level,
      subject,
      value,
      raised: raisedText(alarm.triggeredAt, nowMs),
      dumped: Date.parse(alarm.receivedAt) - Date.parse(alarm.triggeredAt) > DUMPED_AFTER_MS,
      acknowledged: alarm.acknowledgedAt && raisedText(alarm.acknowledgedAt, nowMs),
      cleared: raisedText(alarm.clearedAt, nowMs),
      comment: alarm.comment,
    };
  });
}
