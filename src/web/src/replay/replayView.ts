import { SPACECRAFT_COLOURS } from "../mission/fleetApi";
import type { GlobeSpacecraft, GlobeSun } from "../orbit/globe/drawGlobe";
import { ringAt, type Ring, type SplitTrack, splitTrack } from "../orbit/globe/track";
import type { ArchivePage } from "../telemetry/archivedSeries";
import type { PlotSample } from "../telemetry/plotModel";
import { formatOffset } from "../telemetry/onboardTime";
import type { CatSatParameter } from "./catsatParameters";
import type {
  CatSatTrack,
  EsaState,
  Score,
  WeekSummary,
  FetchProgress,
  FrameAt,
  Heard,
  OpenProgress,
  Playhead,
  Stretch,
  Timeline,
} from "./replayApi";

/** One kept stretch as the Sources card lists it. */
export type StretchRow = {
  id: string;
  /** "18 Oct to 1 Nov 2026" */
  span: string;
  /** "1,412 Frames" */
  frames: string;
  /** "Orbit from 1 Nov 03:55 UTC", or "No orbit for this stretch" */
  orbit: string;
  /** "Partial: SatNOGS refused the token", or null for a whole stretch */
  partial: string | null;
};

const day = (iso: string, withYear: boolean) =>
  new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    ...(withYear ? { year: "numeric" } : {}),
    timeZone: "UTC",
  });

/** A stretch's row: its span, its Frames, its orbit, and why it is partial if it is. */
export function stretchRow(stretch: Stretch): StretchRow {
  const epoch = stretch.element_set?.EPOCH;
  return {
    id: stretch.id,
    span: `${day(stretch.start, false)} to ${day(stretch.end, true)}`,
    frames: `${stretch.frame_count.toLocaleString("en-GB")} ${stretch.frame_count === 1 ? "Frame" : "Frames"}`,
    orbit:
      typeof epoch === "string"
        ? `Orbit from ${day(`${epoch}Z`, false)} ${epoch.slice(11, 16)} UTC`
        : "No orbit for this stretch",
    partial: stretch.partial_reason === null ? null : `Partial: ${stretch.partial_reason}`,
  };
}

/**
 * The fetch's progress line: "Fetching · page 4 · 412 Frames · next request in 0:07" while it
 * runs, how it ended once it has, and nothing before the first.
 */
export function fetchLine(progress: FetchProgress, nowMs: number): string | null {
  const frames = `${progress.frames.toLocaleString("en-GB")} ${progress.frames === 1 ? "Frame" : "Frames"}`;
  switch (progress.state) {
    case "idle":
      return null;
    case "fetching": {
      const parts = ["Fetching", `page ${Math.max(progress.pages, 1)}`, frames];
      if (progress.next_request_at !== null) {
        const seconds = Math.max(
          0,
          Math.ceil((Date.parse(progress.next_request_at) - nowMs) / 1000),
        );
        parts.push(
          `next request in ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`,
        );
      }
      return parts.join(" · ");
    }
    case "kept":
      return `Kept · ${progress.pages} ${progress.pages === 1 ? "page" : "pages"} · ${frames}`;
    case "stopped":
      return progress.frames > 0
        ? `Stopped: ${progress.reason} · ${frames} kept as a partial stretch`
        : `Stopped: ${progress.reason}`;
  }
}

/** S16's header line: what is open, what is opening, or "Nothing open". */
export function openLine(open: OpenProgress | null, stretches: readonly Stretch[]): string {
  if (open === null || open.state === "none" || open.replay_id === null) return "Nothing open";
  if (open.kind === "esa") return weekLine(open);
  const stretch = stretches.find((each) => open.kind === "catsat" && each.id === open.replay_id);
  if (stretch === undefined) return "Nothing open";
  const row = stretchRow(stretch);
  switch (open.state) {
    case "opening":
      return `Opening CatSat · ${row.span} · ${open.sent.toLocaleString("en-GB")} of ${open.total.toLocaleString("en-GB")} Frames sent`;
    case "failed":
      return `CatSat · ${row.span} couldn't be opened: ${open.reason}`;
    default:
      return `CatSat · ${row.span} · ${row.frames}`;
  }
}

/** Millions to one decimal, thousands as they are: "1.2 M", "8,400". */
function count(value: number): string {
  return value >= 1_000_000 ? `${(value / 1_000_000).toFixed(1)} M` : value.toLocaleString("en-GB");
}

function weekLine(open: OpenProgress): string {
  const week = `ESA Mission 2 · week of ${open.replay_id}`;
  switch (open.state) {
    case "opening":
      return open.step === "sending"
        ? `Opening ${week} · ${count(open.sent)} of ${count(open.total)} values sent`
        : `Opening ${week} · reading channel ${open.sent} of ${open.total || 100}`;
    case "failed":
      return `${week} couldn't be opened: ${open.reason}`;
    default:
      return week;
  }
}

/** The open Replay as the Timeline and Plots cards draw it, whatever its kind. */
export type OpenReplay = {
  kind: "catsat" | "esa";
  id: string;
  start: string;
  end: string;
  /** "19 Oct to 2 Nov 2026", or "6 to 13 Mar 2000" */
  span: string;
  timelineUrl: string;
};

/** A Mission 2 week, by its Monday, as the timeline and plots span it: Monday to Monday. */
export function openWeekReplay(week: string): OpenReplay {
  const startMs = Date.parse(`${week}T00:00:00Z`);
  const end = new Date(startMs + 7 * 86_400_000).toISOString().replace(".000Z", "Z");
  return {
    kind: "esa",
    id: week,
    start: `${week}T00:00:00Z`,
    end,
    span: `${day(`${week}T00:00:00Z`, false)} to ${day(end, true)}`,
    timelineUrl: `/api/replay/esa/weeks/${encodeURIComponent(week)}/timeline`,
  };
}

/** A kept CatSat stretch as the timeline and plots span it. */
export function openStretchReplay(stretch: Stretch): OpenReplay {
  return {
    kind: "catsat",
    id: stretch.id,
    start: stretch.start,
    end: stretch.end,
    span: stretchRow(stretch).span,
    timelineUrl: `/api/replay/stretches/${encodeURIComponent(stretch.id)}/timeline`,
  };
}

/** Mission 2's line in the Sources card, by its state: what to do, or what is happening. */
export function esaLine(state: EsaState | null): string | null {
  switch (state?.state) {
    case undefined:
      return null;
    case "missing":
      return "ESA-ADB isn't downloaded. Put Mission 2 in data/esa-adb/ (see the note in docs/agents/commands.md).";
    case "checking":
      return "Checking Mission 2 against Zenodo's checksum and reading its channels. This takes minutes the first time.";
    case "refused":
      return `Mission 2 was refused: ${state.reason}`;
    case "ready": {
      const lastMonday = Date.parse(`${state.weeks.at(-1)}T00:00:00Z`);
      const end = new Date(lastMonday + 7 * 86_400_000).toISOString();
      const weeks = `${state.weeks.length} ${state.weeks.length === 1 ? "week" : "weeks"}`;
      return `${weeks}, ${day(`${state.weeks[0]}T00:00:00Z`, true)} to ${day(end, true)}`;
    }
  }
}

/**
 * The week picker's options, oldest first, each with how far it has gone: "Week of 6 Mar 2000 ·
 * new", "· marked, not revealed", or "· revealed · 3 of 4 found".
 */
export function weekOptions(
  weeks: readonly string[],
  summaries: readonly WeekSummary[] = [],
): { value: string; label: string }[] {
  const byWeek = new Map(summaries.map((each) => [each.week_start, each]));
  return weeks.map((week) => {
    const summary = byWeek.get(week);
    const state =
      summary === undefined
        ? "new"
        : summary.score !== null
          ? `revealed · ${summary.score.found} of ${summary.score.of} found`
          : summary.marks > 0
            ? "marked, not revealed"
            : "new";
    return { value: week, label: `Week of ${day(`${week}T00:00:00Z`, true)} · ${state}` };
  });
}

/** The score line: "Found 3 of 4 · 1 false mark". */
export function scoreLine(score: Score): string {
  const falseMarks = `${score.false_marks} false ${score.false_marks === 1 ? "mark" : "marks"}`;
  return `Found ${score.found} of ${score.of} · ${falseMarks}`;
}

/** A revealed label's chip: FOUND, MISSED, or nothing for a gap, which isn't counted. */
export function labelChip(found: boolean | null): { text: string; tone: string } | null {
  if (found === null) return null;
  return found ? { text: "FOUND", tone: "nominal" } : { text: "MISSED", tone: "alarm" };
}

/** A mark's chip after Reveal: HIT, or FALSE. */
export function markChip(hit: boolean | null | undefined): { text: string; tone: string } | null {
  if (hit === null || hit === undefined) return null;
  return hit ? { text: "HIT", tone: "nominal" } : { text: "FALSE", tone: "" };
}

/** One bar of the timeline: where it sits on the stretch, as fractions of it, and what it says. */
export type TimelineBar = {
  key: string;
  left: number;
  width: number;
  label: string;
  /** Where a click on the bar moves the playhead: the Pass's first Frame. */
  start: string;
};

/** Bars this narrow, a fraction of the stretch, would vanish; each is drawn at least this wide. */
const NARROWEST_BAR = 0.002;

/** The timeline's bars across the stretch, and the line under it on what won't decode. */
export function timelineView(
  timeline: Timeline,
  startIso: string,
  endIso: string,
  kind: "catsat" | "esa" = "catsat",
): { bars: TimelineBar[]; note: string | null; count: string } {
  const startMs = Date.parse(startIso);
  const spanMs = Math.max(1, Date.parse(endIso) - startMs);
  const bars = timeline.heard.map((each) => {
    const left = (Date.parse(each.start) - startMs) / spanMs;
    const width = Math.max(NARROWEST_BAR, (Date.parse(each.end) - Date.parse(each.start)) / spanMs);
    const station = each.observer.split("-")[0] || each.observer;
    const day = new Date(each.start).toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      timeZone: "UTC",
    });
    return {
      key: `${each.observation_id}-${each.observer}-${each.start}`,
      left: Math.min(Math.max(left, 0), 1),
      width,
      label: `${station} · ${day} ${each.start.slice(11, 16)} UTC · ${each.frames.toLocaleString("en-GB")} ${
        kind === "esa"
          ? each.frames === 1
            ? "value"
            : "values"
          : each.frames === 1
            ? "Frame"
            : "Frames"
      }`,
      start: each.start,
    };
  });
  const parts = [];
  if (timeline.not_decoded > 0)
    parts.push(
      `${timeline.not_decoded.toLocaleString("en-GB")} Frames of beacon types not decoded`,
    );
  if (timeline.unreadable > 0)
    parts.push(`${timeline.unreadable.toLocaleString("en-GB")} Frames couldn't be decoded`);
  const count =
    kind === "esa"
      ? `${bars.length} ${bars.length === 1 ? "stretch" : "stretches"} of data`
      : `${bars.length} ${bars.length === 1 ? "Pass" : "Passes"}`;
  return { bars, note: parts.length === 0 ? null : parts.join(" · "), count };
}

/** The playhead on the timeline: where it is across the stretch, and what its line says. */
export type PlayheadView = {
  /** 0 at the stretch's start, 1 at its end. */
  fraction: number;
  /** "1 Nov 07:09:30 UTC" */
  time: string;
  /** "Playing at 60×", "Paused" or "Ended" */
  status: string;
  playing: boolean;
};

/** Where the playhead sits on a stretch; null while nothing plays. */
export function playheadView(
  playhead: Playhead | null,
  startIso: string,
  endIso: string,
): PlayheadView | null {
  if (playhead === null || playhead.state === "none" || playhead.at === null) return null;
  const startMs = Date.parse(startIso);
  const atMs = Date.parse(playhead.at);
  const fraction = (atMs - startMs) / Math.max(1, Date.parse(endIso) - startMs);
  const date = new Date(atMs).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  return {
    fraction: Math.min(Math.max(fraction, 0), 1),
    time: `${date} ${playhead.at.slice(11, 19)} UTC`,
    status:
      playhead.state === "playing"
        ? `Playing at ${playhead.speed}×`
        : playhead.state === "ended"
          ? "Ended"
          : "Paused",
    playing: playhead.state === "playing",
  };
}

/** The moment `fraction` of the way through a stretch, to the whole second, as ISO. */
export function timeAt(fraction: number, startIso: string, endIso: string): string {
  const startMs = Date.parse(startIso);
  const clamped = Math.min(Math.max(fraction, 0), 1);
  const ms = startMs + clamped * (Date.parse(endIso) - startMs);
  return new Date(Math.floor(ms / 1000) * 1000).toISOString().replace(".000Z", "Z");
}

/**
 * Where Next Pass jumps: the start of the first Pass after the one the playhead is in, or after
 * the playhead between Passes; null after the last. Stations heard together count as one Pass.
 */
export function nextPassStart(heard: readonly Heard[], atIso: string): string | null {
  const atMs = Date.parse(atIso);
  let fromMs = atMs;
  // A Pass ends when every bar that overlaps it has ended.
  for (let grew = true; grew;) {
    grew = false;
    for (const each of heard) {
      const startMs = Date.parse(each.start);
      const endMs = Date.parse(each.end);
      if (startMs <= fromMs && endMs > fromMs) {
        fromMs = endMs;
        grew = true;
      }
    }
  }
  const later = heard
    .filter((each) => Date.parse(each.start) > fromMs)
    .sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
  return later[0]?.start ?? null;
}

/** A value at the playhead with its unit: a state by its name, volts to the millivolt. */
export function readoutValue(
  page: ArchivePage | null,
  parameter: Pick<CatSatParameter, "unit">,
): string {
  const sample = page?.samples[0];
  if (sample === undefined) return "No value yet";
  const state = page?.states.get(sample.value);
  if (state !== undefined) return state;
  const number =
    parameter.unit === "V"
      ? sample.value.toFixed(3)
      : Number.isInteger(sample.value)
        ? String(sample.value)
        : String(Number(sample.value.toFixed(3)));
  return parameter.unit ? `${number} ${parameter.unit}` : number;
}

/**
 * How long a Frame took to reach the ground by CatSat's own clock: "+2.0 s" to the tenth under
 * a minute, then minutes, hours or days, as a clock far off reads.
 */
export function gapText(seconds: number): string {
  const size = Math.abs(seconds);
  const sign = seconds < 0 ? "−" : "+";
  if (size < 60) return formatOffset(seconds);
  if (size < 3600) return `${sign}${Math.round(size / 60)} min`;
  if (size < 86_400) return `${sign}${(size / 3600).toFixed(1)} h`;
  return `${sign}${(size / 86_400).toFixed(1)} d`;
}

const clock = (iso: string) => iso.slice(11, 19);

/** The readouts' lines on the last Frame: its two times and their gap, and who heard it. */
export function frameLines(frame: FrameAt | null): { times: string; station: string } | null {
  if (frame === null) return null;
  const gapS = (Date.parse(frame.received_at) - Date.parse(frame.onboard_at)) / 1000;
  return {
    times: `Onboard ${clock(frame.onboard_at)} · received ${clock(frame.received_at)} · ${gapText(gapS)}`,
    station: `Heard by ${frame.observer} · beacon type ${frame.beacon_type}`,
  };
}

/** How old the stretch's element set is at the playhead, or that it has none. */
export function elementSetLine(stretch: Stretch, atIso: string): string {
  const epoch = stretch.element_set?.EPOCH;
  if (typeof epoch !== "string") return "No element set for this stretch";
  const epochMs = Date.parse(`${epoch}Z`);
  const days = (epochMs - Date.parse(atIso)) / 86_400_000;
  const when = `${day(`${epoch}Z`, false)} ${epoch.slice(11, 16)} UTC`;
  const apart =
    Math.abs(days) < 1
      ? `${Math.round(Math.abs(days) * 24)} h`
      : `${Math.abs(days).toFixed(1)} days`;
  return `Element set ${when} · ${apart} ${days >= 0 ? "after" : "before"} the playhead`;
}

/** How long after a Pass's last Frame its station still counts as hearing CatSat. */
const STILL_HEARING_MS = 2 * 60_000;

/** A SatNOGS station hearing CatSat at the playhead, where its grid locator puts it. */
export type HearingStation = { observer: string; longitudeDeg: number; latitudeDeg: number };

/** What S16's globe draws at the playhead. */
export type ReplayGlobeScene = {
  spacecraft: GlobeSpacecraft;
  track: SplitTrack;
  ring: Ring;
  sun: GlobeSun;
  hearing: HearingStation[];
};

/** CatSat on the globe at the playhead, and the stations hearing it then. */
export function replayGlobeScene(
  orbit: CatSatTrack,
  heard: readonly Heard[],
  stretch: Stretch,
  atIso: string,
): ReplayGlobeScene {
  const atMs = Date.parse(atIso);
  const { position } = orbit;
  const placed = new Map(stretch.stations.map((station) => [station.observer, station]));
  const hearing = heard
    .filter(
      (each) => Date.parse(each.start) <= atMs && atMs <= Date.parse(each.end) + STILL_HEARING_MS,
    )
    .flatMap((each) => {
      const station = placed.get(each.observer);
      return station?.latitude_deg == null || station.longitude_deg == null
        ? []
        : [
            {
              observer: each.observer,
              longitudeDeg: station.longitude_deg,
              latitudeDeg: station.latitude_deg,
            },
          ];
    });
  return {
    spacecraft: {
      name: "CatSat",
      colour: SPACECRAFT_COLOURS.white,
      longitudeDeg: position.longitude_deg,
      latitudeDeg: position.latitude_deg,
      altitudeKm: position.altitude_km,
      footprintRadiusDeg: 0,
      stale: false,
    },
    track: splitTrack(
      orbit.ground_track,
      { utcMs: atMs, longitudeDeg: position.longitude_deg, latitudeDeg: position.latitude_deg },
      orbit.eclipses,
    ),
    ring: ringAt({ ...orbit, kind: "track", sim_clock_utc: atIso, offset_s: 0 }, atMs),
    sun: { latitudeDeg: orbit.subsolar_latitude_deg, longitudeDeg: orbit.subsolar_longitude_deg },
    hearing: [...new Map(hearing.map((each) => [each.observer, each])).values()],
  };
}

/** Drags narrower than this, in pixels, are clicks, not marks. */
const NARROWEST_MARK_PX = 4;

/** The interval a drag across a plot covers, to whole seconds; null for a click. */
export function dragInterval(
  fromX: number,
  toX: number,
  area: { left: number; right: number },
  startMs: number,
  endMs: number,
): { startMs: number; endMs: number } | null {
  if (Math.abs(toX - fromX) < NARROWEST_MARK_PX) return null;
  const time = (x: number) => {
    const fraction =
      (Math.min(Math.max(x, area.left), area.right) - area.left) / (area.right - area.left);
    return Math.round((startMs + fraction * (endMs - startMs)) / 1000) * 1000;
  };
  const [first, last] = [time(Math.min(fromX, toX)), time(Math.max(fromX, toX))];
  return last > first ? { startMs: first, endMs: last } : null;
}

/** Where an interval sits across a plot: its left edge and width in pixels, cut at the plot. */
export function bandAt(
  interval: { startMs: number; endMs: number },
  area: { left: number; right: number },
  startMs: number,
  endMs: number,
): { x: number; width: number } | null {
  const span = endMs - startMs;
  const x = (ms: number) =>
    area.left +
    ((Math.min(Math.max(ms, startMs), endMs) - startMs) / span) * (area.right - area.left);
  const left = x(interval.startMs);
  const right = x(interval.endMs);
  return right > left ? { x: left, width: Math.max(1, right - left) } : null;
}

const minute = (ms: number) => new Date(ms).toISOString().slice(11, 16);

/** An interval as the Marks card shows it: "8 Mar 12:00 to 14:00 UTC", or across days. */
export function intervalText(startIso: string, endIso: string): string {
  const startMs = Date.parse(startIso);
  const endMs = Date.parse(endIso);
  const sameDay = startIso.slice(0, 10) === endIso.slice(0, 10);
  const end = sameDay ? minute(endMs) : `${day(endIso, false)} ${minute(endMs)}`;
  return `${day(startIso, false)} ${minute(startMs)} to ${end} UTC`;
}

/** A mark's channel as the Marks card names it. */
export function channelText(channel: number | null): string {
  return channel === null ? "Any channel" : `Channel ${channel}`;
}

/**
 * A dense series cut down for drawing: in each pixel column, its lowest and its highest sample,
 * in time order, so spikes and dips survive. A series that fits isn't touched. An ESA week holds
 * tens of thousands of samples a channel; drawing them all made S16 redraw for seconds.
 */
export function decimate(
  samples: readonly PlotSample[],
  startMs: number,
  endMs: number,
  columns: number,
): readonly PlotSample[] {
  if (samples.length <= columns * 4) return samples;
  const span = Math.max(1, endMs - startMs);
  const kept: PlotSample[] = [];
  let column = Number.NaN;
  let low: PlotSample | null = null;
  let high: PlotSample | null = null;
  const flush = () => {
    if (low === null || high === null) return;
    if (low === high) kept.push(low);
    else kept.push(...(low.timeMs <= high.timeMs ? [low, high] : [high, low]));
  };
  for (const sample of samples) {
    const at = Math.floor(((sample.timeMs - startMs) / span) * columns);
    if (at !== column) {
      flush();
      column = at;
      low = sample;
      high = sample;
    } else {
      if (sample.value < (low as PlotSample).value) low = sample;
      if (sample.value > (high as PlotSample).value) high = sample;
    }
  }
  flush();
  return kept;
}

/** A step this many times a series' middle step is a gap in the data. */
const GAP_TIMES_MEDIAN = 10;

/**
 * A series split at its gaps by its own sampling: a step over ten times its median step. ESA's
 * channels are sampled unevenly and slowly, unlike the one-second housekeeping the Telemetry
 * plots' rule was made for.
 */
export function runsByMedian<T extends { timeMs: number }>(samples: readonly T[]): T[][] {
  if (samples.length < 2) return samples.length === 0 ? [] : [[...samples]];
  const steps = samples.slice(1).map((sample, index) => sample.timeMs - samples[index].timeMs);
  const median = [...steps].sort((a, b) => a - b)[Math.floor(steps.length / 2)];
  const runs: T[][] = [[samples[0]]];
  steps.forEach((step, index) => {
    if (step > GAP_TIMES_MEDIAN * median) runs.push([]);
    runs[runs.length - 1].push(samples[index + 1]);
  });
  return runs;
}
