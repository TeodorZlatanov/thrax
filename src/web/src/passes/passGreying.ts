import type { PassSummary } from "./passesApi";

/** Why a pass is greyed: nothing comes down during it, so it is never the next AOS. */
export type GreyedReason = { kind: "maintenance"; until: string };

/** Why `pass` is greyed, or null when it is usable: it overlaps one of its station's windows. */
export function greyedReason(pass: PassSummary): GreyedReason | null {
  return pass.maintenance ? { kind: "maintenance", until: pass.maintenance.end } : null;
}

/** The passes that aren't greyed, in their order. */
export function usablePasses(passes: readonly PassSummary[]): PassSummary[] {
  return passes.filter((pass) => greyedReason(pass) === null);
}

/**
 * The reason as a row shows it: "Maintenance until 14:00 UTC", with the date before the time
 * ("30 Oct 14:00 UTC") when the window ends on another day than the Sim Clock's `nowMs`.
 */
export function formatGreyedReason(reason: GreyedReason, nowMs: number): string {
  const until = new Date(reason.until);
  const time = until.toISOString().slice(11, 16);
  if (until.toISOString().slice(0, 10) === new Date(nowMs).toISOString().slice(0, 10)) {
    return `Maintenance until ${time} UTC`;
  }
  const month = until.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `Maintenance until ${until.getUTCDate()} ${month} ${time} UTC`;
}
