/** A rectangle on the canvas, in CSS pixels, with y growing downwards. */
export type ScreenBox = { left: number; top: number; right: number; bottom: number };

/** A country name that could be drawn, centred at x, y, with the box its text covers. */
export type CountryLabelCandidate = {
  name: string;
  x: number;
  y: number;
  box: ScreenBox;
  /** The country's area; a larger country's name is kept where two names overlap. */
  areaSteradians: number;
};

/** Whether two boxes share any area; boxes that only touch don't overlap. */
export function boxesOverlap(a: ScreenBox, b: ScreenBox): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/**
 * The country names to draw: largest country first, each kept unless it overlaps a name already
 * kept or a blocked box (a station's marker or name, the spacecraft and its tag). The same
 * candidates always give the same names, so the labels hold still across redraws.
 */
export function chooseCountryLabels(
  candidates: readonly CountryLabelCandidate[],
  blocked: readonly ScreenBox[],
): CountryLabelCandidate[] {
  const byArea = [...candidates].sort((a, b) => b.areaSteradians - a.areaSteradians);
  const kept: CountryLabelCandidate[] = [];
  for (const candidate of byArea) {
    if (blocked.some((box) => boxesOverlap(candidate.box, box))) continue;
    if (kept.some((label) => boxesOverlap(candidate.box, label.box))) continue;
    kept.push(candidate);
  }
  return kept;
}
