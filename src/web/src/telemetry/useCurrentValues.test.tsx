import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES, scenarioAddresses } from "../mission/missionAddresses";
import { MissionAddressesContext } from "../mission/useMissionAddresses";
import { FakeSocket } from "../yamcsFeed/fakeSocket";
import { PARAMETERS } from "./parameters";
import { useCurrentValues } from "./useCurrentValues";

let sockets: FakeSocket[];
let archive: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers();
  sockets = [];
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      readonly url: string;
      constructor(url: string) {
        super();
        this.url = url;
        sockets.push(this);
      }
    },
  );
  archive = vi.fn(async () => new Response(JSON.stringify({ parameter: [] })));
  vi.stubGlobal("fetch", archive);
});
afterEach(() => {
  cleanup();
  // The feed outlives a screen for a moment; let it close before the next test.
  vi.advanceTimersByTime(10_000);
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** One value as Yamcs's feed sends it, recorded from the running app on 2026-12-13. */
function charge(percent: number, second: number) {
  return {
    rawValue: { type: "UINT32", uint32Value: percent * 100 },
    engValue: { type: "DOUBLE", doubleValue: percent },
    generationTime: `2026-10-30T04:05:${second}.185Z`,
    acquisitionStatus: "ACQUIRED",
    monitoringResult: "IN_LIMITS",
    alarmRange: [
      { level: "WARNING", minInclusive: 40 },
      { level: "CRITICAL", minInclusive: 20 },
    ],
    numericId: 1,
  };
}
const MODE = {
  rawValue: { type: "UINT32", uint32Value: 1 },
  engValue: { type: "ENUMERATED", stringValue: "NOMINAL", sint64Value: "1" },
  generationTime: "2026-10-30T04:05:33.185Z",
  monitoringResult: "IN_LIMITS",
  numericId: 2,
};
const MAPPING = { "1": { name: "/BALKAN2/BAT_SOC" }, "2": { name: "/BALKAN2/OBC_MODE" } };

/** Open the newest socket and start its subscription with `values` from Yamcs's cache. */
function begin(values?: object[]): { socket: FakeSocket; call: number } {
  const socket = sockets.at(-1)!;
  socket.onopen?.();
  const call = socket.accept(socket.requests("parameters")[0]);
  socket.say({ type: "parameters", call, data: { mapping: MAPPING, values } });
  return { socket, call };
}

describe("the current values", () => {
  it("asks the mission's Yamcs for every parameter the screens show", () => {
    renderHook(() => useCurrentValues());
    const [socket] = sockets;
    act(() => socket.onopen?.());

    const [{ options }] = socket.requests("parameters");

    expect(socket).toMatchObject({ url: "ws://localhost:3000/yamcs/api/websocket" });
    expect(options).toMatchObject({
      instance: "thrax",
      processor: "realtime",
      sendFromCache: true,
    });
    const names = (options.id as { name: string }[]).map((each) => each.name);
    for (const { name } of PARAMETERS) expect(names).toContain(`/BALKAN2/${name}`);
    expect(names).toContain("/BALKAN2/SAFE_REASON");
  });

  it("starts from Yamcs's cache, then changes only what a packet brings", () => {
    const { result } = renderHook(() => useCurrentValues());
    expect(result.current.snapshot).toBeNull();

    let feed = { socket: sockets[0], call: 0 };
    act(() => {
      feed = begin([charge(68.2, 33), MODE]);
    });
    expect(result.current.snapshot?.BAT_SOC).toMatchObject({
      value: 68.2,
      limit: "ok",
      warning: { min: 40 },
      generationMs: Date.parse("2026-10-30T04:05:33.185Z"),
    });

    const { socket, call } = feed;
    act(() => socket.say({ type: "parameters", call, data: { values: [charge(68.1, 34)] } }));

    expect(result.current.snapshot?.BAT_SOC.value).toBe(68.1);
    expect(result.current.snapshot?.OBC_MODE).toMatchObject({ value: "NOMINAL", stateNumber: 1 });
    expect(result.current.lost).toBe(false);
  });

  it("keeps the last values while Yamcs is lost, and counts the restart after it", () => {
    const { result } = renderHook(() => useCurrentValues());
    act(() => void begin([charge(68.2, 33)]));
    expect(result.current.restarts).toBe(0);

    act(() => {
      sockets[0].drop();
      vi.advanceTimersByTime(3000);
    });
    expect(result.current.lost).toBe(true);
    expect(result.current.snapshot?.BAT_SOC.value).toBe(68.2);

    act(() => void begin([charge(67.9, 59)]));
    expect(result.current).toMatchObject({ lost: false, restarts: 1 });
    expect(result.current.snapshot?.BAT_SOC.value).toBe(67.9);
  });

  it("turns to the archive when Yamcs restarted with nothing in its cache", async () => {
    archive.mockImplementation(async (url: string) => {
      const name = /BALKAN2\/(\w+)/.exec(url)?.[1];
      const parameter =
        name === "BAT_SOC" ? [{ ...charge(55, 10), id: { name: `/BALKAN2/${name}` } }] : [];
      return new Response(JSON.stringify({ parameter }));
    });
    const { result } = renderHook(() => useCurrentValues());

    await act(async () => {
      begin();
      await vi.advanceTimersByTimeAsync(10);
    });

    expect(result.current.snapshot?.BAT_SOC.value).toBe(55);
    expect(result.current.live?.BAT_SOC).toBeUndefined();
  });

  it("keeps the last values after a restart emptied the cache, until the archive answers", async () => {
    archive.mockImplementation(async () => new Response("Starting", { status: 503 }));
    const { result } = renderHook(() => useCurrentValues());
    act(() => void begin([charge(68.2, 33), MODE]));
    act(() => {
      sockets[0].drop();
      vi.advanceTimersByTime(3000);
    });

    await act(async () => {
      begin();
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(result.current.lost).toBe(false);
    expect(result.current.snapshot?.BAT_SOC.value).toBe(68.2);

    archive.mockImplementation(async (url: string) => {
      const found = url.includes("BAT_SOC?");
      const parameter = found ? [{ ...charge(67, 50), id: { name: "/BALKAN2/BAT_SOC" } }] : [];
      return new Response(JSON.stringify({ parameter }));
    });
    await act(async () => void (await vi.advanceTimersByTimeAsync(10_000)));
    expect(result.current.snapshot?.BAT_SOC.value).toBe(67);
  });

  it("never shows one mission's values, or its silence, as the other's", () => {
    let addresses = LIVE_ADDRESSES;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <MissionAddressesContext value={addresses}>{children}</MissionAddressesContext>
    );
    const { result, rerender } = renderHook(() => useCurrentValues(), { wrapper });
    act(() => void begin([charge(68.2, 33)]));
    act(() => {
      sockets[0].drop();
      vi.advanceTimersByTime(3000);
    });
    expect(result.current.lost).toBe(true);

    addresses = scenarioAddresses(39);
    rerender();

    expect(result.current).toMatchObject({ snapshot: null, live: null, lost: false, restarts: 0 });
    act(() => void begin([charge(90, 40)]));
    const [{ options }] = sockets.at(-1)!.requests("parameters");
    expect(options).toMatchObject({ instance: "thrax-scenario" });
    expect(result.current.snapshot?.BAT_SOC.value).toBe(90);
  });

  it("calls Yamcs lost when its values can't be read, until they can", () => {
    const { result } = renderHook(() => useCurrentValues());
    let feed = { socket: sockets[0], call: 0 };
    act(() => {
      feed = begin([charge(68.2, 33)]);
    });
    const { socket, call } = feed;

    const broken = { ...charge(1, 34), generationTime: "never" };
    act(() => socket.say({ type: "parameters", call, data: { values: [broken] } }));
    expect(result.current.lost).toBe(true);
    expect(result.current.snapshot?.BAT_SOC.value).toBe(68.2);

    act(() => socket.say({ type: "parameters", call, data: { values: [charge(68, 35)] } }));
    expect(result.current.lost).toBe(false);
  });
});
