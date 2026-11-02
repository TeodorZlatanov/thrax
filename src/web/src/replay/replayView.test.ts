import { describe, expect, it } from "vitest";

import { CATSAT_PARAMETERS, parameterOptions } from "./catsatParameters";
import {
  type Score,
  parseFetchProgress,
  parseOpenProgress,
  parsePlayhead,
  parseStretches,
  parseTimeline,
} from "./replayApi";
import {
  runsByMedian,
  labelChip,
  markChip,
  scoreLine,
  decimate,
  bandAt,
  channelText,
  dragInterval,
  intervalText,
  esaLine,
  openWeekReplay,
  weekOptions,
  elementSetLine,
  fetchLine,
  frameLines,
  gapText,
  nextPassStart,
  openLine,
  playheadView,
  readoutValue,
  replayGlobeScene,
  stretchRow,
  timeAt,
  timelineView,
} from "./replayView";

const STRETCH = {
  id: "catsat-20261101T180000Z",
  fetched_at: "2026-11-01T18:00:00Z",
  start: "2026-10-18T18:00:00Z",
  end: "2026-11-01T18:00:00Z",
  frame_count: 1412,
  partial_reason: null,
  element_set: { EPOCH: "2026-11-01T03:55:15.765024", NORAD_CAT_ID: 60246 },
  stations: [{ observer: "KB9JHU-EM69uf", latitude_deg: 39.8, longitude_deg: -88.7 }],
};

const PROGRESS = {
  state: "fetching",
  pages: 4,
  frames: 412,
  next_request_at: "2026-11-01T18:00:07Z",
  stretch_id: null,
  reason: null,
};

describe("the stretch list", () => {
  it("takes the replay service's stretches, and refuses anything else", () => {
    expect(parseStretches([STRETCH])).toHaveLength(1);
    expect(() => parseStretches([{ ...STRETCH, frame_count: "many" }])).toThrow(
      "Not a list of stretches",
    );
  });

  it("names a whole stretch's span, Frames and orbit", () => {
    const [stretch] = parseStretches([STRETCH]);

    expect(stretchRow(stretch)).toEqual({
      id: "catsat-20261101T180000Z",
      span: "18 Oct to 1 Nov 2026",
      frames: "1,412 Frames",
      orbit: "Orbit from 1 Nov 03:55 UTC",
      partial: null,
    });
  });

  it("says why a stretch is partial, and when it has no orbit", () => {
    const [stretch] = parseStretches([
      {
        ...STRETCH,
        frame_count: 1,
        partial_reason: "SatNOGS refused the token",
        element_set: null,
      },
    ]);

    expect(stretchRow(stretch)).toMatchObject({
      frames: "1 Frame",
      orbit: "No orbit for this stretch",
      partial: "Partial: SatNOGS refused the token",
    });
  });
});

describe("the fetch's progress line", () => {
  const now = Date.parse("2026-11-01T18:00:00Z");

  it("counts pages and Frames, and the wait before the next request", () => {
    expect(fetchLine(parseFetchProgress(PROGRESS), now)).toBe(
      "Fetching · page 4 · 412 Frames · next request in 0:07",
    );
  });

  it("says how the fetch ended", () => {
    expect(
      fetchLine(parseFetchProgress({ ...PROGRESS, state: "kept", next_request_at: null }), now),
    ).toBe("Kept · 4 pages · 412 Frames");
    expect(
      fetchLine(
        parseFetchProgress({ ...PROGRESS, state: "stopped", reason: "SatNOGS isn't answering" }),
        now,
      ),
    ).toBe("Stopped: SatNOGS isn't answering · 412 Frames kept as a partial stretch");
    expect(
      fetchLine(
        parseFetchProgress({
          ...PROGRESS,
          state: "stopped",
          frames: 0,
          reason: "SatNOGS refused the token",
        }),
        now,
      ),
    ).toBe("Stopped: SatNOGS refused the token");
  });

  it("is nothing before the first fetch", () => {
    expect(
      fetchLine(parseFetchProgress({ ...PROGRESS, state: "idle", pages: 0, frames: 0 }), now),
    ).toBe(null);
  });
});

describe("what is open", () => {
  const [stretch] = parseStretches([STRETCH]);
  const open = {
    state: "open",
    kind: "catsat",
    replay_id: stretch.id,
    sent: 1412,
    total: 1412,
    reason: null,
  };

  it("names the open stretch in the header", () => {
    expect(openLine(parseOpenProgress(open), [stretch])).toBe(
      "CatSat · 18 Oct to 1 Nov 2026 · 1,412 Frames",
    );
  });

  it("counts the Frames sent while it opens, and says why it couldn't", () => {
    expect(openLine(parseOpenProgress({ ...open, state: "opening", sent: 300 }), [stretch])).toBe(
      "Opening CatSat · 18 Oct to 1 Nov 2026 · 300 of 1,412 Frames sent",
    );
    expect(
      openLine(parseOpenProgress({ ...open, state: "failed", reason: "Yamcs can't be reached" }), [
        stretch,
      ]),
    ).toBe("CatSat · 18 Oct to 1 Nov 2026 couldn't be opened: Yamcs can't be reached");
  });

  it("is nothing open before any", () => {
    expect(
      openLine(parseOpenProgress({ ...open, state: "none", kind: null, replay_id: null }), [
        stretch,
      ]),
    ).toBe("Nothing open");
  });
});

describe("the timeline", () => {
  const timeline = parseTimeline({
    heard: [
      {
        observation_id: 15335097,
        observer: "KB9JHU-EM69uf",
        start: "2026-10-25T18:00:00Z",
        end: "2026-10-25T18:00:30Z",
        frames: 3,
      },
    ],
    not_decoded: 212,
    unreadable: 3,
  });

  it("places each observation on the stretch, named by its station", () => {
    const { bars } = timelineView(timeline, "2026-10-18T18:00:00Z", "2026-11-01T18:00:00Z");

    expect(bars).toEqual([
      {
        key: "15335097-KB9JHU-EM69uf-2026-10-25T18:00:00Z",
        left: 0.5,
        width: 0.002,
        label: "KB9JHU · 25 Oct 18:00 UTC · 3 Frames",
        start: "2026-10-25T18:00:00Z",
      },
    ]);
  });

  it("counts what won't decode", () => {
    expect(timelineView(timeline, "2026-10-18T18:00:00Z", "2026-11-01T18:00:00Z").note).toBe(
      "212 Frames of beacon types not decoded · 3 Frames couldn't be decoded",
    );
  });
});

describe("CatSat's parameters", () => {
  it("are 36, each led by its group in the picker", () => {
    expect(CATSAT_PARAMETERS).toHaveLength(36);
    expect(parameterOptions()[0]).toEqual({
      value: "P60_BATT_V",
      label: "Power · Battery voltage (P60)",
    });
    expect(new Set(CATSAT_PARAMETERS.map((each) => each.group))).toEqual(
      new Set(["Power", "ADCS", "Thermal and OBC"]),
    );
  });
});

describe("the playhead", () => {
  const playhead = { state: "playing", at: "2026-10-25T18:00:00Z", speed: 60 } as const;

  it("takes the replay service's playhead, and refuses anything else", () => {
    expect(parsePlayhead(playhead)).toEqual(playhead);
    expect(() => parsePlayhead({ ...playhead, state: "rewinding" })).toThrow("Not a playhead");
  });

  it("sits across the stretch by its time, and says how it plays", () => {
    expect(playheadView(playhead, STRETCH.start, STRETCH.end)).toEqual({
      fraction: 0.5,
      time: "25 Oct 18:00:00 UTC",
      status: "Playing at 60×",
      playing: true,
    });
    expect(playheadView({ ...playhead, state: "paused" }, STRETCH.start, STRETCH.end)?.status).toBe(
      "Paused",
    );
    expect(playheadView({ ...playhead, state: "ended" }, STRETCH.start, STRETCH.end)?.status).toBe(
      "Ended",
    );
  });

  it("isn't drawn while nothing plays", () => {
    expect(playheadView({ state: "none", at: null, speed: 1 }, STRETCH.start, STRETCH.end)).toBe(
      null,
    );
    expect(playheadView(null, STRETCH.start, STRETCH.end)).toBe(null);
  });

  it("turns a place on the timeline into a whole second inside the stretch", () => {
    expect(timeAt(0.5, STRETCH.start, STRETCH.end)).toBe("2026-10-25T18:00:00Z");
    expect(timeAt(0.123456789, STRETCH.start, STRETCH.end)).toBe("2026-10-20T11:28:53Z");
    expect(timeAt(-1, STRETCH.start, STRETCH.end)).toBe(STRETCH.start);
    expect(timeAt(2, STRETCH.start, STRETCH.end)).toBe(STRETCH.end);
  });
});

describe("Next Pass", () => {
  const pass = (start: string, end: string, observer = "KK7IGS-RR-DM42og") => ({
    observation_id: null,
    observer,
    start,
    end,
    frames: 3,
  });
  const heard = [
    pass("2026-10-30T23:18:00Z", "2026-10-30T23:24:00Z"),
    pass("2026-10-30T23:19:00Z", "2026-10-30T23:26:00Z", "F5WK-JN18hp"),
    pass("2026-11-01T07:09:00Z", "2026-11-01T07:15:00Z"),
  ];

  it("jumps from between Passes to the start of the next", () => {
    expect(nextPassStart(heard, "2026-10-29T00:00:00Z")).toBe("2026-10-30T23:18:00Z");
  });

  it("jumps from inside a Pass past every station that heard it", () => {
    expect(nextPassStart(heard, "2026-10-30T23:18:30Z")).toBe("2026-11-01T07:09:00Z");
  });

  it("has nowhere to jump after the last Pass", () => {
    expect(nextPassStart(heard, "2026-11-01T07:10:00Z")).toBe(null);
  });
});

describe("the readouts", () => {
  const voltage = CATSAT_PARAMETERS.find((each) => each.name === "P60_BATT_V")!;
  const mode = CATSAT_PARAMETERS.find((each) => each.name === "ACU_MPPT_MODE")!;
  const current = CATSAT_PARAMETERS.find((each) => each.name === "ACU_CIN_0")!;
  const page = (value: number, states = new Map<number, string>()) => ({
    samples: [{ timeMs: 0, value }],
    states,
    next: null,
  });

  it("gives each value with its unit, a state by its name", () => {
    expect(readoutValue(page(16.318), voltage)).toBe("16.318 V");
    expect(readoutValue(page(16.3), voltage)).toBe("16.300 V");
    expect(readoutValue(page(482), current)).toBe("482 mA");
    expect(readoutValue(page(1, new Map([[1, "FIXED"]])), mode)).toBe("FIXED");
    expect(readoutValue(page(0.1234567), { ...current, unit: "" })).toBe("0.123");
  });

  it("says when the playhead is before a parameter's first value", () => {
    expect(readoutValue({ samples: [], states: new Map(), next: null }, voltage)).toBe(
      "No value yet",
    );
    expect(readoutValue(null, voltage)).toBe("No value yet");
  });

  it("puts a Frame's onboard and reception times side by side, with the gap", () => {
    expect(
      frameLines({
        onboard_at: "2026-11-01T12:00:03Z",
        received_at: "2026-11-01T12:00:05.100Z",
        observer: "KK7IGS-RR-DM42og",
        beacon_type: 5,
      }),
    ).toEqual({
      times: "Onboard 12:00:03 · received 12:00:05 · +2.1 s",
      station: "Heard by KK7IGS-RR-DM42og · beacon type 5",
    });
    expect(frameLines(null)).toBe(null);
  });

  it("signs the gap, and gives a clock far off in larger units", () => {
    expect(gapText(-0.04)).toBe("+0.0 s");
    expect(gapText(-3.26)).toBe("−3.3 s");
    expect(gapText(600)).toBe("+10 min");
    expect(gapText(-5400)).toBe("−1.5 h");
    expect(gapText(3 * 86_400)).toBe("+3.0 d");
  });

  it("says how far the element set is from the playhead", () => {
    expect(elementSetLine(STRETCH, "2026-10-25T18:00:00Z")).toBe(
      "Element set 1 Nov 03:55 UTC · 6.4 days after the playhead",
    );
    expect(elementSetLine(STRETCH, "2026-11-01T06:00:00Z")).toBe(
      "Element set 1 Nov 03:55 UTC · 2 h before the playhead",
    );
    expect(elementSetLine({ ...STRETCH, element_set: null }, "2026-11-01T06:00:00Z")).toBe(
      "No element set for this stretch",
    );
  });
});

describe("S16's globe", () => {
  const orbit = {
    kind: "track" as const,
    computed_for_utc: "2026-10-25T18:00:00Z",
    element_set_epoch: "2026-11-01T03:55:15Z",
    step_s: 30,
    ground_track: [
      { utc: "2026-10-25T17:59:30Z", latitude_deg: 10, longitude_deg: 20 },
      { utc: "2026-10-25T18:00:00Z", latitude_deg: 11, longitude_deg: 21 },
      { utc: "2026-10-25T18:00:30Z", latitude_deg: 12, longitude_deg: 22 },
    ],
    orbit_path: [
      { latitude_deg: 11, longitude_deg: 21, altitude_km: 340 },
      { latitude_deg: 12, longitude_deg: 22, altitude_km: 340 },
    ],
    eclipses: [],
    position: { latitude_deg: 11, longitude_deg: 21, altitude_km: 340 },
    subsolar_latitude_deg: -12,
    subsolar_longitude_deg: 100,
  };
  const heard = (observer: string, start: string, end: string) => ({
    observation_id: null,
    observer,
    start,
    end,
    frames: 4,
  });
  const stretch = {
    ...STRETCH,
    stations: [
      { observer: "KB9JHU-EM69uf", latitude_deg: 39.8, longitude_deg: -88.7 },
      { observer: "F5WK-JN18hp", latitude_deg: 48.6, longitude_deg: 2.4 },
      { observer: "NOLOCATOR", latitude_deg: null, longitude_deg: null },
    ],
  };

  it("draws CatSat by name where the orbit puts it, with the Sun's night side", () => {
    const scene = replayGlobeScene(orbit, [], stretch, "2026-10-25T18:00:00Z");

    expect(scene.spacecraft).toMatchObject({ name: "CatSat", longitudeDeg: 21, latitudeDeg: 11 });
    expect(scene.sun).toEqual({ latitudeDeg: -12, longitudeDeg: 100 });
    expect(scene.track.past.length + scene.track.future.length).toBeGreaterThan(0);
  });

  it("marks the stations hearing CatSat at the playhead, and only those it can place", () => {
    const scene = replayGlobeScene(
      orbit,
      [
        heard("KB9JHU-EM69uf", "2026-10-25T17:55:00Z", "2026-10-25T17:59:00Z"),
        heard("F5WK-JN18hp", "2026-10-25T18:10:00Z", "2026-10-25T18:20:00Z"),
        heard("NOLOCATOR", "2026-10-25T17:58:00Z", "2026-10-25T18:05:00Z"),
      ],
      stretch,
      "2026-10-25T18:00:00Z",
    );

    // KB9JHU heard its last Frame a minute ago; F5WK hears CatSat only later.
    expect(scene.hearing).toEqual([
      { observer: "KB9JHU-EM69uf", longitudeDeg: -88.7, latitudeDeg: 39.8 },
    ]);
  });
});

describe("an ESA week", () => {
  const opening = {
    state: "opening",
    kind: "esa",
    replay_id: "2000-03-06",
    sent: 37,
    total: 100,
    reason: null,
  } as const;

  it("names the week in the header, and how far opening it has gone", () => {
    expect(openLine({ ...opening, step: "reading" }, [])).toBe(
      "Opening ESA Mission 2 · week of 2000-03-06 · reading channel 37 of 100",
    );
    expect(openLine({ ...opening, step: "sending", sent: 1_234_567, total: 3_400_000 }, [])).toBe(
      "Opening ESA Mission 2 · week of 2000-03-06 · 1.2 M of 3.4 M values sent",
    );
    expect(openLine({ ...opening, state: "open" }, [])).toBe("ESA Mission 2 · week of 2000-03-06");
  });

  it("spans Monday to Monday", () => {
    expect(openWeekReplay("2000-03-06")).toEqual({
      kind: "esa",
      id: "2000-03-06",
      start: "2000-03-06T00:00:00Z",
      end: "2000-03-13T00:00:00Z",
      span: "6 Mar to 13 Mar 2000",
      timelineUrl: "/api/replay/esa/weeks/2000-03-06/timeline",
    });
  });

  it("says what Mission 2 needs, or what it spans", () => {
    expect(esaLine({ state: "missing", reason: null, weeks: [] })).toContain("data/esa-adb/");
    expect(esaLine({ state: "refused", reason: "a checksum", weeks: [] })).toBe(
      "Mission 2 was refused: a checksum",
    );
    expect(esaLine({ state: "ready", reason: null, weeks: ["2000-01-03", "2003-06-30"] })).toBe(
      "2 weeks, 3 Jan 2000 to 7 Jul 2003",
    );
    expect(esaLine({ state: "ready", reason: null, weeks: ["2000-03-06"] })).toBe(
      "1 week, 6 Mar 2000 to 13 Mar 2000",
    );
    expect(weekOptions(["2000-01-03"])).toEqual([
      { value: "2000-01-03", label: "Week of 3 Jan 2000 · new" },
    ]);
  });
});

describe("marks", () => {
  const area = { left: 40, right: 440 };
  const start = Date.parse("2000-03-06T00:00:00Z");
  const end = Date.parse("2000-03-13T00:00:00Z");

  it("turns a drag across a plot into an interval of whole seconds, either way round", () => {
    const interval = dragInterval(240, 140, area, start, end);
    expect(interval).toEqual({
      startMs: Date.parse("2000-03-07T18:00:00Z"),
      endMs: Date.parse("2000-03-09T12:00:00Z"),
    });
    expect(dragInterval(10, 60, area, start, end)?.startMs).toBe(start);
  });

  it("takes a short drag for a click", () => {
    expect(dragInterval(200, 202, area, start, end)).toBe(null);
  });

  it("places a mark as a band on the plot, cut at its edges", () => {
    expect(
      bandAt(
        { startMs: Date.parse("2000-03-07T18:00:00Z"), endMs: Date.parse("2000-03-09T12:00:00Z") },
        area,
        start,
        end,
      ),
    ).toEqual({ x: 140, width: 100 });
    expect(bandAt({ startMs: start - 1e9, endMs: start + 3_024_000 }, area, start, end)).toEqual({
      x: 40,
      width: 2,
    });
  });

  it("names a mark's interval and channel", () => {
    expect(intervalText("2000-03-08T12:00:00Z", "2000-03-08T14:00:00Z")).toBe(
      "8 Mar 12:00 to 14:00 UTC",
    );
    expect(intervalText("2000-03-08T23:00:00Z", "2000-03-09T01:30:00Z")).toBe(
      "8 Mar 23:00 to 9 Mar 01:30 UTC",
    );
    expect(channelText(null)).toBe("Any channel");
    expect(channelText(12)).toBe("Channel 12");
  });
});

describe("drawing a dense series", () => {
  const sample = (timeMs: number, value: number) => ({ timeMs, value });

  it("keeps each column's lowest and highest sample, in time order", () => {
    const samples = Array.from({ length: 100 }, (_, index) =>
      sample(index, index === 37 ? 99 : index === 12 ? -5 : 1),
    );

    const kept = decimate(samples, 0, 100, 2);

    // Two columns: 0 to 49 holds the dip at 12 and the spike at 37; 50 to 99 is flat.
    expect(kept).toEqual([sample(12, -5), sample(37, 99), sample(50, 1)]);
  });

  it("leaves a series that fits alone", () => {
    const samples = [sample(0, 1), sample(10, 2)];
    expect(decimate(samples, 0, 100, 400)).toBe(samples);
  });
});

describe("Reveal", () => {
  const summary = (week_start: string, marks: number, score: Score | null = null) => ({
    week_start,
    marks,
    revealed_at: score === null ? null : "2026-11-02T18:00:00Z",
    score,
  });

  it("marks each week in the picker by how far it has gone", () => {
    expect(
      weekOptions(
        ["2000-01-03", "2000-01-10", "2000-01-17"],
        [summary("2000-01-10", 2), summary("2000-01-17", 3, { found: 3, of: 4, false_marks: 1 })],
      ).map((each) => each.label),
    ).toEqual([
      "Week of 3 Jan 2000 · new",
      "Week of 10 Jan 2000 · marked, not revealed",
      "Week of 17 Jan 2000 · revealed · 3 of 4 found",
    ]);
  });

  it("gives the score as a line", () => {
    expect(scoreLine({ found: 3, of: 4, false_marks: 1 })).toBe("Found 3 of 4 · 1 false mark");
    expect(scoreLine({ found: 0, of: 2, false_marks: 0 })).toBe("Found 0 of 2 · 0 false marks");
  });

  it("chips each label found or missed, and each mark hit or false; a gap gets none", () => {
    expect(labelChip(true)).toEqual({ text: "FOUND", tone: "nominal" });
    expect(labelChip(false)).toEqual({ text: "MISSED", tone: "alarm" });
    expect(labelChip(null)).toBe(null);
    expect(markChip(true)).toEqual({ text: "HIT", tone: "nominal" });
    expect(markChip(false)).toEqual({ text: "FALSE", tone: "" });
    expect(markChip(null)).toBe(null);
  });
});

describe("gaps in an ESA channel", () => {
  it("break the line where a step is over ten times the channel's middle step", () => {
    const times = [0, 30, 55, 90, 120, 1000, 1030, 1065];
    const runs = runsByMedian(times.map((timeMs) => ({ timeMs })));

    expect(runs.map((run) => run.map((each) => each.timeMs))).toEqual([
      [0, 30, 55, 90, 120],
      [1000, 1030, 1065],
    ]);
  });
});

describe("an ESA week's timeline", () => {
  it("counts stretches of data and values, not Passes and Frames", () => {
    const view = timelineView(
      {
        heard: [
          {
            observation_id: null,
            observer: "Mission 2",
            start: "2000-03-06T00:00:00Z",
            end: "2000-03-12T23:59:30Z",
            frames: 80640,
          },
        ],
        not_decoded: 0,
        unreadable: 0,
      },
      "2000-03-06T00:00:00Z",
      "2000-03-13T00:00:00Z",
      "esa",
    );

    expect(view.count).toBe("1 stretch of data");
    expect(view.bars[0].label).toBe("Mission 2 · 6 Mar 00:00 UTC · 80,640 values");
  });
});
