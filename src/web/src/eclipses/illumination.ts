import { formatPassTime } from "../passes/passTimes";
import type { EclipseSummary, EclipsesAnswer } from "./eclipsesApi";

/** Whether the spacecraft is sunlit at a moment, and when that next changes (null if never). */
export type Illumination = { sunlit: boolean; nextChange: string | null };

/** What the illumination badge shows; `hidden` when there is no orbit to have a shadow on. */
export type IlluminationBadgeView =
  | { kind: "hidden" }
  | { kind: "predicting" }
  | {
      kind: "state";
      sunlit: boolean;
      /** "12 min 50 s left" until the change; null when none is coming. */
      left: string | null;
      /** The change and its time, or why there is none to give. */
      detail: string;
      stale: boolean;
    };

/** The illumination at `nowMs`: in eclipse from an entry up to, not including, its exit. */
export function illuminationAt(eclipses: readonly EclipseSummary[], nowMs: number): Illumination {
  for (const eclipse of eclipses) {
    if (nowMs < Date.parse(eclipse.entry)) return { sunlit: true, nextChange: eclipse.entry };
    if (nowMs < Date.parse(eclipse.exit)) return { sunlit: false, nextChange: eclipse.exit };
  }
  return { sunlit: true, nextChange: null };
}

/** A countdown in words, rounded up to the second: "8 min 02 s", "45 s", "1 h 02 min 10 s". */
export function formatCountdownInWords(ms: number): string {
  const total = Math.max(0, Math.ceil(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = String(total % 60).padStart(2, "0");
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, "0")} min ${seconds} s`;
  if (minutes > 0) return `${minutes} min ${seconds} s`;
  return `${total} s`;
}

/** The illumination badge for the latest eclipses answer, counted against `nowMs`. */
export function illuminationBadge(
  answer: EclipsesAnswer | null,
  stale: boolean,
  nowMs: number,
): IlluminationBadgeView {
  if (answer?.kind === "no_orbit_data") return { kind: "hidden" };
  if (answer?.kind !== "eclipses") return { kind: "predicting" };
  const { sunlit, nextChange } = illuminationAt(answer.eclipses, nowMs);
  const staleLine = stale ? "Stale: Flight Dynamics isn't responding. Retrying." : null;
  if (nextChange === null) {
    return {
      kind: "state",
      sunlit,
      left: null,
      detail: staleLine ?? "No eclipse in the next 24 hours",
      stale,
    };
  }
  const countdown = formatCountdownInWords(Date.parse(nextChange) - nowMs);
  const time = `${formatPassTime(nextChange, nowMs)} UTC`;
  return {
    kind: "state",
    sunlit,
    left: `${countdown} left`,
    detail: staleLine ?? (sunlit ? `Eclipse at ${time}` : `Sunlight at ${time}`),
    stale,
  };
}
