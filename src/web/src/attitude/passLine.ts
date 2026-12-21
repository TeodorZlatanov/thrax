import type { CommandStage, HistoryRow } from "../commanding/commandingView";
import type { EclipseSummary } from "../eclipses/eclipsesApi";
import type { PassSummary } from "../passes/passesApi";
import { nextPass, passesInProgress } from "../passes/passTimes";

/** Everything the line along the foot is worked out from. */
export type PassLineInputs = {
  /** The Passes still to end that can be used, in AOS order. */
  passes: readonly PassSummary[];
  /** The newest Pass in the pass log; null before the first. */
  lastPass: { stationName: string; losMs: number } | null;
  /** Past and coming, in any order; one may appear twice. */
  eclipses: readonly EclipseSummary[];
  /** The Command history; null before Yamcs answers. */
  history: readonly HistoryRow[] | null;
  stationNames: ReadonlyMap<string, string>;
  /** The station Frames come through; null outside contact. */
  heardBy: string | null;
  nowMs: number;
};

/** A named point on the line; `share` runs from 0 at its start to 1 at its end. */
export type LineMark = { share: number; name: string; time: string };

/** A Command that has gone up. */
export type CommandMark = LineMark & { id: string; stage: CommandStage };

/** A Command where its dot stands on the screen, which may be a little before its time. */
export type CommandDot = CommandMark & { xPx: number };

/** The line from AOS to LOS, or between two Passes from LOS to AOS. */
export type PassLine = {
  start: LineMark;
  end: LineMark;
  /** How far along it is now. */
  now: number;
  eclipses: { from: number; to: number }[];
  /** Where an eclipse begins or ends on the line. */
  changes: LineMark[];
  /** Oldest first. */
  commands: CommandMark[];
};

/** Longer arguments than this say less on a line than the Command's name alone. */
const LONGEST_NAME = 24;
const CHARACTER_PX = 6.8;
const GAP_PX = 14;
/** A dot is as wide as this to a pointer, so nearer ones would cover each other. */
const DOT_PX = 24;

function formatTime(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19);
}

function commandName(row: HistoryRow): string {
  const full = [row.command, ...Object.values(row.values)].join(" ");
  return full.length > LONGEST_NAME ? row.command : full;
}

/** Whether a Command left the ground: one queued, removed or refused a link never did. */
function wentUp({ steps }: HistoryRow): boolean {
  return steps.some(({ name, status }) => name === "Sent" && status === "OK");
}

type Ends = { fromMs: number; toMs: number; start: string; end: string };

function endsOf(inputs: PassLineInputs): Ends | null {
  const { passes, lastPass, stationNames, heardBy, nowMs } = inputs;
  const named = (pass: PassSummary) => {
    return (stationNames.get(pass.station_id) ?? pass.station_id).toUpperCase();
  };
  const current = passesInProgress(passes, nowMs);
  const pass = current.find((each) => each.station_id === heardBy) ?? current[0];
  if (pass) {
    return {
      fromMs: Date.parse(pass.aos),
      toMs: Date.parse(pass.los),
      start: `AOS ${named(pass)}`,
      end: "LOS",
    };
  }
  const next = nextPass(passes, nowMs);
  if (!next) return null;
  const last = lastPass && lastPass.losMs <= nowMs ? lastPass : null;
  return {
    fromMs: last?.losMs ?? new Date(nowMs).setUTCHours(0, 0, 0, 0),
    toMs: Date.parse(next.aos),
    start: last ? `LOS ${last.stationName.toUpperCase()}` : "Today",
    end: `AOS ${named(next)}`,
  };
}

/** Work out the line at `nowMs`; null with no Pass under way or to come. */
export function passLine(inputs: PassLineInputs): PassLine | null {
  const ends = endsOf(inputs);
  if (!ends) return null;
  const { fromMs, toMs } = ends;
  const shareOf = (ms: number) => Math.min(1, Math.max(0, (ms - fromMs) / (toMs - fromMs)));
  const mark = (ms: number, name: string): LineMark => {
    return { share: shareOf(ms), name, time: formatTime(ms) };
  };
  const on = (ms: number) => ms > fromMs && ms < toMs;

  const spans: { entryMs: number; exitMs: number }[] = [];
  for (const { entry, exit } of inputs.eclipses) {
    const span = { entryMs: Date.parse(entry), exitMs: Date.parse(exit) };
    const outside = span.exitMs <= fromMs || span.entryMs >= toMs;
    const known = spans.some((each) => each.entryMs < span.exitMs && span.entryMs < each.exitMs);
    if (!outside && !known) spans.push(span);
  }
  spans.sort((first, second) => first.entryMs - second.entryMs);

  return {
    start: mark(fromMs, ends.start),
    end: mark(toMs, ends.end),
    now: shareOf(inputs.nowMs),
    eclipses: spans.map(({ entryMs, exitMs }) => ({ from: shareOf(entryMs), to: shareOf(exitMs) })),
    changes: spans.flatMap(({ entryMs, exitMs }) => [
      ...(on(entryMs) ? [mark(entryMs, "Eclipse")] : []),
      ...(on(exitMs) ? [mark(exitMs, "Sunlight")] : []),
    ]),
    commands: (inputs.history ?? [])
      .filter(wentUp)
      .filter((row) => row.sentMs >= fromMs && row.sentMs <= Math.min(toMs, inputs.nowMs))
      .toSorted((first, second) => first.sentMs - second.sentMs)
      .map((row) => ({ ...mark(row.sentMs, commandName(row)), id: row.id, stage: row.stage })),
  };
}

type Span = readonly [number, number];

/** How wide a mark's words are, about: the name over the time, in letters of much one width. */
function widthOf(mark: LineMark): number {
  return Math.max(mark.name.length, mark.time.length) * CHARACTER_PX;
}

/** Where a label centred on its dot lies once it is kept inside the line. */
export function labelLeft(mark: LineMark | CommandDot, widthPx: number): number {
  const width = widthOf(mark);
  const x = "xPx" in mark ? mark.xPx : mark.share * widthPx;
  return Math.min(widthPx - width, Math.max(0, x - width / 2));
}

/**
 * Where each Command's dot stands on a line `widthPx` wide, oldest first. Ones sent together stand
 * side by side, so that each can be pointed at: the newest at its time, the others just before it.
 */
export function commandDots({ commands }: PassLine, widthPx: number): CommandDot[] {
  const places = commands.map(({ share }) => share * widthPx);
  for (let index = places.length - 2; index >= 0; index--) {
    places[index] = Math.min(places[index], places[index + 1] - DOT_PX);
  }
  // None before the line's start: there they stand after it instead.
  for (let index = 0; index < places.length; index++) {
    places[index] = Math.max(places[index], index === 0 ? 0 : places[index - 1] + DOT_PX);
  }
  return commands.map((command, index) => ({ ...command, xPx: places[index] }));
}

/**
 * Which labels fit on a line `widthPx` wide. The two ends always do; under the line an eclipse
 * gives way to them, and above it an older Command to a newer one.
 */
export function shownLabels(
  line: PassLine,
  dots: readonly CommandDot[],
  widthPx: number,
): { changes: ReadonlySet<LineMark>; dots: ReadonlySet<CommandDot> } {
  const fitting = <Mark extends LineMark>(marks: readonly Mark[], taken: Span[]) => {
    const shown = new Set<Mark>();
    for (const mark of marks) {
      const left = labelLeft(mark, widthPx);
      const right = left + widthOf(mark);
      if (taken.some(([from, to]) => left < to + GAP_PX && from < right + GAP_PX)) continue;
      taken.push([left, right]);
      shown.add(mark);
    }
    return shown;
  };
  return {
    changes: fitting(line.changes, [
      [0, widthOf(line.start)],
      [widthPx - widthOf(line.end), widthPx],
    ]),
    dots: fitting(dots.toReversed(), []),
  };
}
