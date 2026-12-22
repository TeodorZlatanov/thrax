import type { PassSummary } from "./passesApi";

/** A pass's length as the list shows it: "9 min 42 s", or "42 s" under a minute. */
export function formatDuration(seconds: number): string {
  const whole = Math.round(seconds);
  const minutes = Math.floor(whole / 60);
  return minutes > 0 ? `${minutes} min ${whole % 60} s` : `${whole} s`;
}

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec".split(" ");

/** A UTC day as "29 Oct". The browser's own formatter is far too slow for every row each second. */
function formatDay(when: Date): string {
  return `${when.getUTCDate()} ${MONTHS[when.getUTCMonth()]}`;
}

/**
 * A pass time in UTC, `HH:MM:SS`, with the date before it ("29 Oct 03:14:05") when it falls on
 * another day than the Sim Clock's.
 */
export function formatPassTime(utc: string, simClockMs: number): string {
  const when = new Date(utc);
  const iso = when.toISOString();
  const time = iso.slice(11, 19);
  const sameDay = iso.slice(0, 10) === new Date(simClockMs).toISOString().slice(0, 10);
  return sameDay ? time : `${formatDay(when)} ${time}`;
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

/** A countdown in whole seconds, rounded up: "7:42" under an hour, "1:23:45" above. */
export function formatCountdown(ms: number): string {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}`
    : `${minutes}:${seconds}`;
}

/** The passes in progress at `nowMs`, earliest AOS first, among those `shows` keeps. */
export function passesInProgress(
  passes: readonly PassSummary[],
  nowMs: number,
  shows: (stationId: string) => boolean = () => true,
): PassSummary[] {
  return passes.filter((pass) => shows(pass.station_id) && isInProgress(pass, nowMs));
}

/** The first pass with its AOS after `nowMs`, among those `shows` keeps; null if none. */
export function nextPass(
  passes: readonly PassSummary[],
  nowMs: number,
  shows: (stationId: string) => boolean = () => true,
): PassSummary | null {
  return passes.find((pass) => shows(pass.station_id) && Date.parse(pass.aos) > nowMs) ?? null;
}

/** A UTC time to the minute, with its day: "30 Oct 03:14". */
export function formatUtcDayAndMinute(utc: string): string {
  const when = new Date(utc);
  return `${formatDay(when)} ${when.toISOString().slice(11, 16)}`;
}

/** A pass's AOS as a short date and time for messages about later days: "30 Oct 03:14 UTC". */
export function formatLaterAos(pass: PassSummary): string {
  return `${formatUtcDayAndMinute(pass.aos)} UTC`;
}
