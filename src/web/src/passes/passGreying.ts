import type { PassSummary } from "./passesApi";

/** Why a pass is greyed: nothing comes down during it, so it is never the next AOS. */
export type GreyedReason =
  | { kind: "maintenance"; until: string }
  | { kind: "offline" }
  | { kind: "serving"; spacecraft: string };

/**
 * What greying needs besides the pass. The emulator answers for every station at once, so its
 * loss makes every station Offline together.
 */
export type GreyingContext = {
  emulatorLost: boolean;
  /**
   * The passes in progress whose station serves another spacecraft now, by pass id, with that
   * spacecraft's name; absent where nothing says.
   */
  servingOther?: ReadonlyMap<string, string>;
};

/**
 * Why `pass` is greyed, or null when it is usable: its station is Offline, or the pass overlaps
 * one of its station's maintenance windows, or the station serves another spacecraft now. Offline
 * wins, since nothing is known of the station.
 */
export function greyedReason(
  pass: PassSummary,
  { emulatorLost, servingOther }: GreyingContext,
): GreyedReason | null {
  if (emulatorLost) return { kind: "offline" };
  if (pass.maintenance) return { kind: "maintenance", until: pass.maintenance.end };
  const spacecraft = servingOther?.get(pass.id);
  return spacecraft === undefined ? null : { kind: "serving", spacecraft };
}

/** The passes that aren't greyed, in their order. */
export function usablePasses(
  passes: readonly PassSummary[],
  context: GreyingContext,
): PassSummary[] {
  return passes.filter((pass) => greyedReason(pass, context) === null);
}

/**
 * A UTC time as "14:00 UTC", with the date before it ("30 Oct 14:00 UTC") when it falls on
 * another day than the Sim Clock's `nowMs`.
 */
export function formatUntil(utc: string, nowMs: number): string {
  const until = new Date(utc);
  const time = until.toISOString().slice(11, 16);
  if (until.toISOString().slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10)) {
    return `${time} UTC`;
  }
  const month = until.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${until.getUTCDate()} ${month} ${time} UTC`;
}

/** The reason as a row shows it, such as "Maintenance until 14:00 UTC" or "Station offline". */
export function formatGreyedReason(reason: GreyedReason, nowMs: number): string {
  switch (reason.kind) {
    case "offline":
      return "Station offline";
    case "maintenance":
      return `Maintenance until ${formatUntil(reason.until, nowMs)}`;
    case "serving":
      return `Station serves ${reason.spacecraft} now`;
  }
}
