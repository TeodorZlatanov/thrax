import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { isLost, usePoll } from "./usePoll";

const parse = (body: unknown) => body;

afterEach(() => {
  vi.restoreAllMocks();
});

describe("isLost", () => {
  it("is not lost until 3 seconds have passed without an answer", () => {
    expect(isLost({ latest: null, lastAnswerAtMs: 10_000, checkedAtMs: 12_999 })).toBe(false);
  });

  it("is lost once 3 seconds have passed without an answer", () => {
    expect(isLost({ latest: "old", lastAnswerAtMs: 10_000, checkedAtMs: 13_000 })).toBe(true);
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
});
