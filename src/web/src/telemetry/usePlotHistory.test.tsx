import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePlotHistory } from "./usePlotHistory";

const NOW = Date.parse("2026-10-30T04:10:00Z");

let answers: boolean;
let samples: number[];

beforeEach(() => {
  vi.useFakeTimers();
  answers = true;
  samples = [70, 69];
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      if (!answers) return new Response("Bad gateway", { status: 502 });
      const parameter = samples.map((value, minute) => ({
        id: { name: "BAT_SOC", namespace: "/BALKAN2" },
        engValue: { type: "DOUBLE", doubleValue: value },
        generationTime: `2026-10-30T04:0${minute}:00Z`,
      }));
      return new Response(JSON.stringify({ parameter }));
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settle = (ms = 0) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

function plot() {
  return renderHook(({ key }) => usePlotHistory("BAT_SOC", 0, key, undefined, NOW), {
    initialProps: { key: "between passes #0" },
  });
}

function shown(history: ReturnType<typeof usePlotHistory>) {
  return history.kind === "loaded"
    ? history.series.samples.map((each) => each.value)
    : history.kind;
}

describe("the plot's read of the archive", () => {
  it("keeps trying a read after an interruption until the archive answers", async () => {
    const { result, rerender } = plot();
    await settle();
    expect(shown(result.current)).toEqual([70, 69]);

    answers = false;
    samples = [70, 69, 68];
    rerender({ key: "between passes #1" });
    await settle();
    expect(shown(result.current)).toEqual([70, 69]);

    answers = true;
    await settle(10_000);
    expect(shown(result.current)).toEqual([70, 69, 68]);
  });

  it("loads by itself once Yamcs is up, when the screen opened while it was down", async () => {
    answers = false;
    const { result } = plot();
    await settle();
    expect(shown(result.current)).toBe("failed");

    answers = true;
    await settle(10_000);
    expect(shown(result.current)).toEqual([70, 69]);
  });

  it("reads once when the archive answers", async () => {
    plot();
    await settle(60_000);

    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
