import type { PassSummary } from "./passesApi";

/** A pass's length as the list shows it: "9 min 42 s", or "42 s" under a minute. */
export function formatDuration(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  return minutes > 0 ? `${minutes} min ${whole % 60} s` : `${whole} s`;
}

/**
 * A pass time in UTC, `HH:MM:SS`, with the date before it ("29 Oct 03:14:05") when it falls on
 * another day than the Sim Clock's.
 */
export function formatPassTime(utc: string, simClockMs: number): string {
  const when = new Date(utc);
  const time = when.toISOString().slice(11, 19);
  const sameDay =
    when.toISOString().slice(0, 10) === new Date(simClockMs).toISOString().slice(0, 10);
  if (sameDay) return time;
  const month = when.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${when.getUTCDate()} ${month} ${time}`;
}

/** The passes that haven't ended by `nowMs`; one leaves the list on the second of its LOS. */
export function passesStillToEnd(passes: readonly PassSummary[], nowMs: number): PassSummary[] {
  return passes.filter((pass) => Date.parse(pass.los) > nowMs);
}

/** Whether a pass is in progress at `nowMs`: from its AOS up to, not including, its LOS. */
export function isInProgress(pass: PassSummary, nowMs: number): boolean {
  return Date.parse(pass.aos) <= nowMs && nowMs < Date.parse(pass.los);
}

/** How far through a pass `nowMs` is, from 0 at AOS to 1 at LOS. */
export function passProgress(pass: PassSummary, nowMs: number): number {
  const aos = Date.parse(pass.aos);
  const fraction = (nowMs - aos) / (Date.parse(pass.los) - aos);
  return Math.min(1, Math.max(0, fraction));
}
