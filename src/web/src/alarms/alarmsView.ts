import { PARAMETERS } from "../telemetry/parameters";
import { formatValue } from "../telemetry/telemetryView";
import type { Alarm, AlarmLevel, CrossedLimit } from "./alarmsApi";

/** An alarm's state, as its chip says it. */
export type AlarmState = "UNACKNOWLEDGED" | "ACKNOWLEDGED";

/** One row of S9's open alarms card. */
export type AlarmRow = {
  key: string;
  level: AlarmLevel;
  /** The parameter's name in the XTCE, "BAT_SOC". */
  parameter: string;
  /** "10.0 %", or an enumeration's label. */
  value: string;
  /** "below 20 %"; null for an enumeration alarm. */
  limit: string | null;
  /** UTC, "14:02:11", with the day before it when it isn't today's: the sample's own time. */
  raised: string;
  /** Raised from a sample that came down in a Dump, not live. */
  dumped: boolean;
  state: AlarmState;
  outOfLimits: boolean;
};

/** What the alarm notice shows: the newest alarm waiting, and how many others wait. */
export type AlarmNoticeView = {
  alarm: Alarm;
  parameter: string;
  /** "18.2 % · below 20 %": the value and the limit it crossed. */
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
export function byUrgency(alarms: readonly Alarm[]): Alarm[] {
  return [...alarms].sort(
    (a, b) =>
      LEVEL_ORDER[a.level] - LEVEL_ORDER[b.level] ||
      Date.parse(b.triggeredAt) - Date.parse(a.triggeredAt),
  );
}

/** Which alarm a row or the notice is: its processor, parameter and Yamcs's number for it. */
export function alarmKey(alarm: Alarm): string {
  return `${alarm.processor}:${alarm.name}:${alarm.seqNum}`;
}

/** The open card's rows. Yamcs's active list is exactly what the card holds. */
export function alarmRows(alarms: readonly Alarm[], nowMs: number): AlarmRow[] {
  return byUrgency(alarms).map((alarm) => {
    const parameter = parameterOf(alarm.name);
    const { unit, decimals } = unitOf(parameter);
    return {
      key: alarmKey(alarm),
      level: alarm.level,
      parameter,
      value: formatValue({ value: alarm.value }, decimals, unit, parameter),
      limit: alarm.limit && limitText(alarm.limit, parameter),
      raised: raisedText(alarm.triggeredAt, nowMs),
      dumped: alarm.processor === "dump",
      state: alarm.acknowledged ? "ACKNOWLEDGED" : "UNACKNOWLEDGED",
      outOfLimits: alarm.outOfLimits,
    };
  });
}

/** The top bar's count of unacknowledged alarms and its colour. */
export function alarmCount(alarms: readonly Alarm[]): AlarmCount {
  const waiting = alarms.filter((alarm) => !alarm.acknowledged);
  if (waiting.length === 0) return null;
  return {
    count: waiting.length,
    tone: waiting.some((alarm) => alarm.level === "ALARM") ? "alarm" : "warning",
  };
}

/** S9's header line: "2 unacknowledged", or that none waits. */
export function headerLine(alarms: readonly Alarm[]): string {
  const waiting = alarms.filter((alarm) => !alarm.acknowledged).length;
  return waiting === 0 ? "Nothing waits to be acknowledged" : `${waiting} unacknowledged`;
}

/**
 * The notice's alarm: the newest to arrive of those waiting to be acknowledged, so a Dump's old
 * sample is shown when it comes down, not buried under its own early time.
 */
export function alarmNotice(alarms: readonly Alarm[]): AlarmNoticeView | null {
  const waiting = alarms
    .filter((alarm) => !alarm.acknowledged)
    .sort((a, b) => Date.parse(b.receivedAt) - Date.parse(a.receivedAt));
  const [alarm] = waiting;
  if (alarm === undefined) return null;
  const parameter = parameterOf(alarm.name);
  const { unit, decimals } = unitOf(parameter);
  const value = formatValue({ value: alarm.value }, decimals, unit, parameter);
  const limit = alarm.limit ? ` · ${limitText(alarm.limit, parameter)}` : "";
  return {
    alarm,
    parameter,
    reading: `${value}${limit}`,
    dumped:
      alarm.processor === "dump"
        ? `Seen in a Dump, at ${new Date(alarm.triggeredAt).toISOString().slice(11, 16)} UTC`
        : null,
    more: waiting.length - 1,
  };
}
