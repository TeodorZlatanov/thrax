import type { LimitState } from "./yamcsApi";

const CHIPS: Record<Exclude<LimitState, "none">, { className: string; word: string }> = {
  ok: { className: "chip", word: "OK" },
  warn: { className: "chip warning", word: "WARN" },
  alarm: { className: "chip alarm", word: "ALARM" },
};

/** A value's limit state as a chip with its word, so colour never carries it alone. */
export function LimitChip({ limit, greyed }: { limit: LimitState; greyed: boolean }) {
  if (limit === "none") return null;
  const chip = CHIPS[limit];
  return <span className={greyed ? "chip" : chip.className}>{chip.word}</span>;
}
