import type { Handover } from "./handoverApi";

/** S8's handover card in words. */
export type HandoverCardView = {
  /** "Handover · signed 07:58 UTC", with the day when it wasn't signed today. */
  label: string;
  summary: string;
  /** "9 open alarms", "1 open alarm", "No open alarms". */
  alarms: string;
  /** "3 open Anomalies", "1 open Anomaly", "No open Anomalies". */
  anomalies: string;
};

function count(n: number, one: string, many: string): string {
  if (n === 0) return `No ${many}`;
  return n === 1 ? `1 ${one}` : `${n} ${many}`;
}

/** The card's label, summary and counts, the counts as the handover's report gave them. */
export function handoverCardView(handover: Handover, nowMs: number): HandoverCardView {
  const signed = new Date(handover.signed_at).toISOString();
  const today = new Date(nowMs).toISOString().slice(0, 10);
  const when =
    signed.slice(0, 10) === today
      ? signed.slice(11, 16)
      : `${signed.slice(0, 10)} ${signed.slice(11, 16)}`;
  return {
    label: `Handover · signed ${when} UTC`,
    summary: handover.summary,
    alarms: count(handover.report.open_alarms.length, "open alarm", "open alarms"),
    anomalies: count(handover.report.open_anomalies.length, "open Anomaly", "open Anomalies"),
  };
}
