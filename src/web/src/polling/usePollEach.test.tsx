import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { isLost } from "./usePoll";
import { usePollEach } from "./usePollEach";

const REQUESTS = [
  { key: "one", url: "/one" },
  { key: "two", url: "/two" },
];
const parse = (body: unknown) => body as number;

let down: Set<string>;

beforeEach(() => {
  vi.useFakeTimers();
  down = new Set();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      down.has(url) ? new Response("", { status: 503 }) : Response.json(1),
    ),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const pass = (ms: number) => act(async () => vi.advanceTimersByTimeAsync(ms));

it("answers once every address has, and is lost while one doesn't", async () => {
  down.add("/two");
  const { result } = renderHook(() => usePollEach(REQUESTS, 1000, parse));

  await pass(4000);
  expect(result.current.latest).toBeNull();
  expect(isLost(result.current)).toBe(true);

  down.clear();
  await pass(1000);
  expect(result.current.latest?.map((each) => each.key)).toEqual(["one", "two"]);
  expect(isLost(result.current)).toBe(false);
});

it("keeps a silent one's last answer as lost when each stands alone", async () => {
  const { result } = renderHook(() => usePollEach(REQUESTS, 1000, parse, { partial: true }));
  await pass(0);
  down.add("/two");

  await pass(1000);

  expect(result.current.latest).toEqual([
    { key: "one", answer: 1, lost: false },
    { key: "two", answer: 1, lost: true },
  ]);
  expect(isLost(result.current)).toBe(false);
});

it("asks nothing when there is nothing to ask", async () => {
  renderHook(() => usePollEach([], 1000, parse));
  await pass(5000);

  expect(fetch).not.toHaveBeenCalled();
});
