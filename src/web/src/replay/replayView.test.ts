import { describe, expect, it } from "vitest";

import { parseFetchProgress, parseStretches } from "./replayApi";
import { fetchLine, stretchRow } from "./replayView";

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
