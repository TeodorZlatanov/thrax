import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import {
  appendLiveValue,
  type ArchivedSeries,
  fetchArchivedSeries,
  MAX_ARCHIVE_PAGES,
  mergeReread,
  parseArchivePage,
  rereadKey,
} from "./archivedSeries";
import { WINDOW_MS } from "./plotModel";

const NOW = Date.parse("2026-10-29T12:24:00Z");

function sample(time: string, value: number) {
  return {
    id: { name: "BAT_SOC", namespace: "/BALKAN2" },
    engValue: { type: "DOUBLE", doubleValue: value },
    generationTime: time,
  };
}

/** A fake archive answering the given pages in order, recording each URL asked. */
function archiveOf(pages: unknown[]) {
  const asked: string[] = [];
  const getJson = async (url: string) => {
    asked.push(url);
    const page = pages[asked.length - 1];
    if (page === undefined) throw new Error("Asked past the last page");
    return page;
  };
  return { asked, getJson };
}

describe("the archive pager", () => {
  it("stops when the window is covered", async () => {
    const { asked, getJson } = archiveOf([
      { parameter: [sample("2026-10-29T09:00:00Z", 90)], continuationToken: "abc" },
      { parameter: [sample("2026-10-29T09:00:01Z", 91)] },
    ]);

    const series = await fetchArchivedSeries(
      LIVE_ADDRESSES,
      "BAT_SOC",
      NOW - WINDOW_MS,
      NOW,
      getJson,
    );

    expect(asked).toHaveLength(2);
    expect(series.samples.map((entry) => entry.value)).toEqual([90, 91]);
  });

  it("asks for the next page with Yamcs's continuation token, oldest first", async () => {
    const { asked, getJson } = archiveOf([
      { parameter: [], continuationToken: "abc" },
      { parameter: [] },
    ]);

    await fetchArchivedSeries(LIVE_ADDRESSES, "BAT_SOC", NOW - WINDOW_MS, NOW, getJson);

    const second = new URL(asked[1] ?? "", "http://thrax");
    expect(second.pathname).toBe("/yamcs/api/archive/thrax/parameters/BALKAN2/BAT_SOC");
    expect(second.searchParams.get("next")).toBe("abc");
    expect(second.searchParams.get("order")).toBe("asc");
    expect(second.searchParams.get("start")).toBe("2026-10-28T12:24:00.000Z");
    expect(second.searchParams.get("stop")).toBe("2026-10-29T12:24:00.000Z");
  });

  it("reads an empty window in one page", async () => {
    const { asked, getJson } = archiveOf([{}]);

    const series = await fetchArchivedSeries(
      LIVE_ADDRESSES,
      "BAT_SOC",
      NOW - WINDOW_MS,
      NOW,
      getJson,
    );

    expect(asked).toHaveLength(1);
    expect(series.samples).toEqual([]);
  });

  it("gives up on an archive that never ends", async () => {
    const getJson = async () => ({ parameter: [], continuationToken: "again" });

    await expect(fetchArchivedSeries(LIVE_ADDRESSES, "BAT_SOC", 0, NOW, getJson)).rejects.toThrow(
      `more than ${MAX_ARCHIVE_PAGES} pages`,
    );
  });
});

describe("an archive page", () => {
  it("plots a state, which the archive gives as a string, by its raw number", () => {
    const page = parseArchivePage({
      parameter: [
        {
          rawValue: { type: "UINT32", uint32Value: 1 },
          engValue: { type: "STRING", stringValue: "ON" },
          generationTime: "2026-10-29T09:00:00Z",
        },
      ],
    });

    expect(page.samples).toEqual([{ timeMs: Date.parse("2026-10-29T09:00:00Z"), value: 1 }]);
    expect(page.states.get(1)).toBe("ON");
  });

  it("refuses a sample without a generation time", () => {
    expect(() =>
      parseArchivePage({ parameter: [{ engValue: { type: "DOUBLE", doubleValue: 1 } }] }),
    ).toThrow("generation time");
  });
});

describe("a live value", () => {
  const series: ArchivedSeries = {
    samples: [
      { timeMs: NOW - WINDOW_MS - 1000, value: 80 },
      { timeMs: NOW - 2000, value: 90 },
    ],
    states: new Map(),
  };
  const live = (generationMs: number) => ({
    value: 91,
    generationMs,
    limit: "ok" as const,
    warning: null,
    alarm: null,
  });

  it("is appended when newer, and samples older than 24 hours drop off", () => {
    const next = appendLiveValue(series, live(NOW - 1000), NOW);

    expect(next.samples).toEqual([
      { timeMs: NOW - 2000, value: 90 },
      { timeMs: NOW - 1000, value: 91 },
    ]);
  });

  it("leaves the series alone when it isn't newer than the last sample", () => {
    expect(appendLiveValue(series, live(NOW - 2000), NOW)).toBe(series);
  });

  it("plots a state by its number and keeps its name", () => {
    const state = { ...live(NOW - 1000), value: "SAFE", stateNumber: 2 };

    const next = appendLiveValue(series, state, NOW);

    expect(next.samples.at(-1)).toEqual({ timeMs: NOW - 1000, value: 2 });
    expect(next.states.get(2)).toBe("SAFE");
  });
});

describe("a dumped minute that also came down live", () => {
  it("is plotted once, though the archive holds it twice", async () => {
    const { getJson } = archiveOf([
      {
        parameter: [
          sample("2026-10-29T09:00:00Z", 90),
          sample("2026-10-29T09:00:00Z", 90),
          sample("2026-10-29T09:00:01Z", 91),
        ],
      },
    ]);

    const series = await fetchArchivedSeries(
      LIVE_ADDRESSES,
      "BAT_SOC",
      NOW - WINDOW_MS,
      NOW,
      getJson,
    );

    expect(series.samples.map((entry) => entry.value)).toEqual([90, 91]);
  });
});

describe("reading the archive again", () => {
  const at = (time: string, value: number) => ({ timeMs: Date.parse(time), value });
  const STOP = Date.parse("2026-10-29T12:24:00Z");

  it("takes the fresh read, with dumped values the shown series never had", () => {
    const shown: ArchivedSeries = { samples: [at("2026-10-29T12:23:59Z", 80)], states: new Map() };
    const fetched: ArchivedSeries = {
      samples: [at("2026-10-29T03:00:00Z", 60), at("2026-10-29T12:23:59Z", 80)],
      states: new Map(),
    };

    expect(mergeReread(fetched, shown, STOP)).toBe(fetched);
  });

  it("keeps the live values that arrived while the read was under way", () => {
    const live = at("2026-10-29T12:24:01Z", 81);
    const shown: ArchivedSeries = {
      samples: [at("2026-10-29T12:23:59Z", 80), live],
      states: new Map([[1, "NOMINAL"]]),
    };
    const fetched: ArchivedSeries = {
      samples: [at("2026-10-29T03:00:00Z", 60), at("2026-10-29T12:23:59Z", 80)],
      states: new Map(),
    };

    const merged = mergeReread(fetched, shown, STOP);

    expect(merged.samples).toEqual([...fetched.samples, live]);
    expect(merged.states.get(1)).toBe("NOMINAL");
  });

  it("happens every 15 s while a station is in contact, and once more when contact ends", () => {
    const start = Date.parse("2026-10-29T12:24:00Z");

    expect(rereadKey(true, start, 0)).toBe(rereadKey(true, start + 14_999, 0));
    expect(rereadKey(true, start + 15_000, 0)).not.toBe(rereadKey(true, start, 0));
    expect(rereadKey(false, start, 0)).not.toBe(rereadKey(true, start, 0));
    expect(rereadKey(false, start, 0)).toBe(rereadKey(false, start + 3_600_000, 0));
  });

  it("is read again after the feed started over, also between passes", () => {
    expect(rereadKey(false, NOW, 1)).not.toBe(rereadKey(false, NOW, 0));
  });
});
