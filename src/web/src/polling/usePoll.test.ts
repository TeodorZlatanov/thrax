import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isLost, usePoll } from "./usePoll";

const parse = (body: unknown) => body;

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("isLost", () => {
  it("is not lost until a request has gone 3 seconds without an answer", () => {
    expect(isLost({ latest: null, waitingSinceMs: 10_000, checkedAtMs: 12_999 })).toBe(false);
  });

  it("is lost once a request has gone 3 seconds without an answer", () => {
    expect(isLost({ latest: "old", waitingSinceMs: 10_000, checkedAtMs: 13_000 })).toBe(true);
  });

  it("is not lost while its last request was answered, however long ago", () => {
    expect(isLost({ latest: "old", waitingSinceMs: null, checkedAtMs: 60_000 })).toBe(false);
  });
});

describe("usePoll", () => {
  it("asks nothing while its URL is null", () => {
    const fetch = vi.spyOn(globalThis, "fetch");

    renderHook(() => usePoll(null, 1000, parse));

    expect(fetch).not.toHaveBeenCalled();
  });

  it("asks at once when the URL is set", () => {
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(Response.json({}));

    const { rerender } = renderHook(({ url }) => usePoll(url, 1000, parse), {
      initialProps: { url: null as string | null },
    });
    rerender({ url: "/api/fd/look-angles" });

    expect(fetch).toHaveBeenCalledWith("/api/fd/look-angles", expect.anything());
  });

  it("doesn't look lost while a slow poll waits for its next answer", async () => {
    vi.useFakeTimers();
    const answerIn50Ms = () =>
      new Promise<Response>((resolve) => setTimeout(() => resolve(Response.json({})), 50));
    vi.spyOn(globalThis, "fetch").mockImplementation(answerIn50Ms);

    const { result } = renderHook(() => usePoll("/api/fd/passes", 10_000, parse));
    await act(() => vi.advanceTimersByTimeAsync(50));
    await act(() => vi.advanceTimersByTimeAsync(10_000 - 50 + 10));

    expect(isLost(result.current)).toBe(false);
  });

  it("looks lost once a request has gone 3 seconds without an answer", async () => {
    vi.useFakeTimers();
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => Response.json({}));
    const { result } = renderHook(() => usePoll("/api/fd/passes", 10_000, parse));
    await act(() => vi.advanceTimersByTimeAsync(0));

    vi.mocked(globalThis.fetch).mockRejectedValue(new TypeError("Failed to fetch"));
    await act(() => vi.advanceTimersByTimeAsync(10_000 + 2999));
    expect(isLost(result.current)).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(1));

    expect(isLost(result.current)).toBe(true);
  });

  it("asks a slow endpoint again within seconds of a failure, not at the next poll", async () => {
    vi.useFakeTimers();
    const fetch = vi.spyOn(globalThis, "fetch").mockImplementation(async () => Response.json({}));
    fetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    renderHook(() => usePoll("/api/fd/passes", 300_000, parse));
    await act(async () => vi.advanceTimersByTimeAsync(2000));
    expect(fetch).toHaveBeenCalledTimes(2);

    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});
