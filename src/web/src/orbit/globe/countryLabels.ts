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
 * Where a name is tried, in its own line heights from its label point and in this order: on it, a
 * line below, a line above, a line and a half right and left, then the four corners between those.
 * The shifts stay small: a name moved further lands on a neighbour and names the wrong country.
 */
const NAME_SHIFTS_IN_LINES: readonly { right: number; down: number }[] = [
  { right: 0, down: 0 },
  { right: 0, down: 1 },
  { right: 0, down: -1 },
  { right: 1.5, down: 0 },
  { right: -1.5, down: 0 },
  { right: 1.5, down: 1 },
  { right: -1.5, down: 1 },
  { right: 1.5, down: -1 },
  { right: -1.5, down: -1 },
];

function shifted(candidate: CountryLabelCandidate, right: number, down: number) {
  const { box } = candidate;
  return {
    ...candidate,
    x: candidate.x + right,
    y: candidate.y + down,
    box: {
      left: box.left + right,
      top: box.top + down,
      right: box.right + right,
      bottom: box.bottom + down,
    },
  };
}

/**
 * The country names to draw: largest country first, each at the first place near its label point
 * (`NAME_SHIFTS_IN_LINES`) where it overlaps neither a name already kept nor a blocked box (a
 * station's marker or name, the spacecraft and its tag), and left out when every place does. The
 * same candidates always give the same names in the same places, so the labels hold still across
 * redraws.
 */
export function chooseCountryLabels(
  candidates: readonly CountryLabelCandidate[],
  blocked: readonly ScreenBox[],
): CountryLabelCandidate[] {
  const byArea = [...candidates].sort((a, b) => b.areaSteradians - a.areaSteradians);
  const kept: CountryLabelCandidate[] = [];
  const isFree = (box: ScreenBox) =>
    !blocked.some((other) => boxesOverlap(box, other)) &&
    !kept.some((label) => boxesOverlap(box, label.box));
  for (const candidate of byArea) {
    const line = candidate.box.bottom - candidate.box.top;
    for (const shift of NAME_SHIFTS_IN_LINES) {
      const placed = shifted(candidate, shift.right * line, shift.down * line);
      if (isFree(placed.box)) {
        kept.push(placed);
        break;
      }
    }
  }
  return kept;
}

const RADIANS = Math.PI / 180;
/** A country name's height on the globe, in CSS pixels, with a little air. */
const NAME_HEIGHT = 14;
/** How much more room a name gets than it needs face on, as the globe's edge squeezes the land. */
const ROOM = 1.6;

/**
 * The countries whose names never touch another's while the globe turns, the largest first. It
 * depends only on the globe's size, so the same names stay on however far it has turned.
 */
export function roomyCountryNames<
  Country extends { name: string; longitudeDeg: number; latitudeDeg: number },
>(largestFirst: readonly Country[], radius: number, widthOf: (name: string) => number): Country[] {
  const kept: { country: Country; width: number }[] = [];
  for (const country of largestFirst) {
    const width = widthOf(country.name);
    const touches = kept.some(({ country: other, width: otherWidth }) => {
      const eastDeg = ((country.longitudeDeg - other.longitudeDeg + 540) % 360) - 180;
      const northDeg = country.latitudeDeg - other.latitudeDeg;
      const middle = ((country.latitudeDeg + other.latitudeDeg) / 2) * RADIANS;
      const east = Math.abs(eastDeg) * RADIANS * Math.cos(middle) * radius;
      const north = Math.abs(northDeg) * RADIANS * radius;
      return east < ((width + otherWidth) / 2) * ROOM && north < NAME_HEIGHT * ROOM;
    });
    if (!touches) kept.push({ country, width });
  }
  return kept.map(({ country }) => country);
}
