import { alarmKey, alarmRows } from "../alarms/alarmsView";
import type { MissionAlarm } from "../alarms/useAlarms";
import type { AnomalySummary } from "../anomalies/anomaliesApi";
import type { HistoryEntry, QueuedCommand } from "../commanding/commandingApi";
import { historyRow } from "../commanding/commandingView";
import type { LogbookEntry } from "../logbook/logbookApi";
import type { ScheduleRow } from "../schedule/scheduleView";
import type { LoggedPass } from "../stations/passLogApi";
import type { HandoverReport } from "./handoverApi";

/**
 * What one spacecraft's part of a draft is built from: the answers S4, S5, S6, S9, S11 and S12
 * already read.
 */
export type DraftInputs = {
  /** The spacecraft's name. */
  spacecraft: string;
  /** Where the draft starts: the last handover's end, or 24 hours ago. */
  fromMs: number;
  /** Now, where the draft ends. */
  toMs: number;
  passLog: readonly LoggedPass[];
  /** Both processors' active alarms, as S9 reads them. */
  alarms: readonly MissionAlarm[];
  anomalies: readonly AnomalySummary[];
  /** Yamcs's command history from at least `fromMs`. */
  history: readonly HistoryEntry[];
  queue: readonly QueuedCommand[];
  /** The Onboard Schedule's entries, as S6 lists them. */
  schedule: readonly ScheduleRow[];
  /** The Operator's notes from `fromMs` on. */
  notes: readonly LogbookEntry[];
};

const iso = (ms: number) => new Date(ms).toISOString();
const within = (ms: number, { fromMs, toMs }: DraftInputs) => ms > fromMs && ms <= toMs;

/** "mode=SAFE from=…", as the command history writes a Command's arguments. */
function argumentsText(values: Readonly<Record<string, string>>): string {
  return Object.entries(values)
    .map(([name, value]) => `${name}=${value}`)
    .join(" ");
}

/**
 * One spacecraft's part of the handover's report, from everything since the last one: the passes that ended in the range,
 * the alarms and Anomalies still open, the Commands sent in it and still queued, the Onboard
 * Schedule, and the notes written in it.
 */
export function handoverDraft(inputs: DraftInputs): HandoverReport {
  const byKey = new Map(inputs.alarms.map((alarm) => [alarmKey(alarm), alarm]));
  const { spacecraft } = inputs;
  return {
    passes: inputs.passLog
      .filter((logged) => within(Date.parse(logged.los), inputs))
      .toSorted((a, b) => Date.parse(a.aos) - Date.parse(b.aos))
      .map((logged) => ({
        spacecraft,
        station: logged.station_name,
        aos: iso(Date.parse(logged.aos)),
        los: iso(Date.parse(logged.los)),
        frames_received: logged.frames_received,
        frames_lost: logged.frames_lost,
        best_link_margin_db: logged.best_link_margin_db,
        cut: logged.cut,
      })),
    open_alarms: alarmRows(inputs.alarms, inputs.toMs).flatMap((row) => {
      const alarm = byKey.get(row.key);
      if (!alarm) return [];
      const subject = row.value ? `${row.subject} ${row.value}` : row.subject;
      return [
        {
          spacecraft,
          level: row.level,
          subject,
          raised_at: iso(Date.parse(alarm.triggeredAt)),
          state: row.state,
        },
      ];
    }),
    open_anomalies: inputs.anomalies
      .filter((anomaly) => anomaly.state !== "CLOSED")
      .map((anomaly) => ({
        spacecraft,
        number: anomaly.number,
        title: anomaly.title,
        state: anomaly.state,
      })),
    commands_sent: inputs.history
      .map((entry) => historyRow(entry, null, inputs.toMs))
      .filter((row) => within(row.sentMs, inputs))
      .toSorted((a, b) => a.sentMs - b.sentMs)
      .map((row) => ({
        spacecraft,
        command: row.command,
        arguments: row.arguments,
        sent_at: iso(row.sentMs),
        stage: row.stage,
      })),
    commands_queued: inputs.queue.map((queued) => ({
      spacecraft,
      command: queued.name,
      arguments: argumentsText(queued.values),
    })),
    schedule: inputs.schedule.map((row) => ({
      spacecraft,
      runs_at: iso(row.runAtMs),
      command: row.command,
      arguments: row.arguments,
    })),
    notes: inputs.notes
      .filter((note) => within(Date.parse(note.at), inputs))
      .map((note) => ({ spacecraft, at: iso(Date.parse(note.at)), text: note.text })),
  };
}

/** Every spacecraft's part as one report, each section's timed items in time order. */
export function joinReports(parts: readonly HandoverReport[]): HandoverReport {
  const byTime = (one: string, other: string) => Date.parse(one) - Date.parse(other);
  return {
    passes: parts.flatMap((part) => part.passes).toSorted((a, b) => byTime(a.aos, b.aos)),
    open_alarms: parts.flatMap((part) => part.open_alarms),
    open_anomalies: parts.flatMap((part) => part.open_anomalies),
    commands_sent: parts
      .flatMap((part) => part.commands_sent)
      .toSorted((a, b) => byTime(a.sent_at, b.sent_at)),
    commands_queued: parts.flatMap((part) => part.commands_queued),
    schedule: parts
      .flatMap((part) => part.schedule)
      .toSorted((a, b) => byTime(a.runs_at, b.runs_at)),
    notes: parts.flatMap((part) => part.notes).toSorted((a, b) => byTime(a.at, b.at)),
  };
}

/** One section of a report as the panel shows it: its title and one line per item. */
export type ReportSection = { title: string; lines: string[] };

/** A UTC time, "14:02:11", with its day before it when it isn't `nowMs`'s UTC day. */
function dayTime(isoText: string, nowMs: number): string {
  const at = new Date(isoText).toISOString();
  const time = at.slice(11, 19);
  return at.slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10)
    ? time
    : `${at.slice(0, 10)} ${time}`;
}

const anomalyName = (number: number) => `AN-${String(number).padStart(4, "0")}`;
const withArguments = (command: string, args: string) => (args ? `${command} ${args}` : command);

/**
 * The report's sections in words, in the order the handover gives them. Each line starts with its
 * spacecraft's name when the report is about more than one.
 */
export function reportSections(report: HandoverReport, nowMs: number): ReportSection[] {
  const named = new Set(
    Object.values(report).flatMap((items) => items.map((item) => item.spacecraft)),
  );
  const of = (item: { spacecraft: string }) => (named.size > 1 ? `${item.spacecraft} · ` : "");
  return [
    {
      title: "Passes",
      lines: report.passes.map(
        (logged) =>
          `${of(logged)}${logged.station} · ${dayTime(logged.aos, nowMs)} to ${dayTime(logged.los, nowMs)} · ` +
          `${logged.frames_received} Frames, ${logged.frames_lost} lost, ` +
          `best ${logged.best_link_margin_db.toFixed(1)} dB${logged.cut ? " · cut" : ""}`,
      ),
    },
    {
      title: "Open alarms",
      lines: report.open_alarms.map(
        (alarm) =>
          `${of(alarm)}${alarm.level} · ${alarm.subject} · raised ${dayTime(alarm.raised_at, nowMs)} · ${alarm.state}`,
      ),
    },
    {
      title: "Open Anomalies",
      lines: report.open_anomalies.map(
        (anomaly) =>
          `${of(anomaly)}${anomalyName(anomaly.number)} · ${anomaly.title} · ${anomaly.state}`,
      ),
    },
    {
      title: "Commands sent",
      lines: report.commands_sent.map(
        (sent) =>
          `${of(sent)}${dayTime(sent.sent_at, nowMs)} · ${withArguments(sent.command, sent.arguments)} · ${sent.stage}`,
      ),
    },
    {
      title: "Commands queued for the next Pass",
      lines: report.commands_queued.map(
        (queued) => `${of(queued)}${withArguments(queued.command, queued.arguments)}`,
      ),
    },
    {
      title: "Onboard Schedule",
      lines: report.schedule.map(
        (entry) =>
          `${of(entry)}${dayTime(entry.runs_at, nowMs)} · ${withArguments(entry.command, entry.arguments)}`,
      ),
    },
    {
      title: "Notes",
      lines: report.notes.map((note) => `${of(note)}${dayTime(note.at, nowMs)} · ${note.text}`),
    },
  ];
}
