import { describe, expect, it } from "vitest";

import {
  appendLiveValue,
  type ArchivedSeries,
  fetchArchivedSeries,
  MAX_ARCHIVE_PAGES,
  parseArchivePage,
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

    const series = await fetchArchivedSeries("BAT_SOC", NOW - WINDOW_MS, NOW, getJson);

    expect(asked).toHaveLength(2);
    expect(series.samples.map((entry) => entry.value)).toEqual([90, 91]);
  });

  it("asks for the next page with Yamcs's continuation token, oldest first", async () => {
    const { asked, getJson } = archiveOf([
      { parameter: [], continuationToken: "abc" },
      { parameter: [] },
    ]);

    await fetchArchivedSeries("BAT_SOC", NOW - WINDOW_MS, NOW, getJson);

    const second = new URL(asked[1] ?? "", "http://thrax");
    expect(second.pathname).toBe("/yamcs/api/archive/thrax/parameters/BALKAN2/BAT_SOC");
    expect(second.searchParams.get("next")).toBe("abc");
    expect(second.searchParams.get("order")).toBe("asc");
    expect(second.searchParams.get("start")).toBe("2026-10-28T12:24:00.000Z");
    expect(second.searchParams.get("stop")).toBe("2026-10-29T12:24:00.000Z");
  });

  it("reads an empty window in one page", async () => {
    const { asked, getJson } = archiveOf([{}]);

    const series = await fetchArchivedSeries("BAT_SOC", NOW - WINDOW_MS, NOW, getJson);

    expect(asked).toHaveLength(1);
    expect(series.samples).toEqual([]);
  });

  it("gives up on an archive that never ends", async () => {
    const getJson = async () => ({ parameter: [], continuationToken: "again" });

    await expect(fetchArchivedSeries("BAT_SOC", 0, NOW, getJson)).rejects.toThrow(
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
