import { describe, expect, it } from "vitest";

import { CATSAT_PARAMETERS, parameterOptions } from "./catsatParameters";
import {
  parseFetchProgress,
  parseOpenProgress,
  parsePlayhead,
  parseStretches,
  parseTimeline,
} from "./replayApi";
import {
  fetchLine,
  nextPassStart,
  openLine,
  playheadView,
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
  const open = { state: "open", stretch_id: stretch.id, sent: 1412, total: 1412, reason: null };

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
      openLine(parseOpenProgress({ ...open, state: "none", stretch_id: null }), [stretch]),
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
