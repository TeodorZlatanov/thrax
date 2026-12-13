import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { type FakeSocket, stubSockets } from "../yamcsFeed/fakeSocket";
import { useAlarms } from "./useAlarms";

let sockets: FakeSocket[];
let fetched: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers();
  sockets = stubSockets();
  fetched = vi.fn(async () => Response.json({}));
  vi.stubGlobal("fetch", fetched);
});
afterEach(() => {
  cleanup();
  // The feed outlives a screen for a moment; let it close before the next test.
  vi.advanceTimersByTime(10_000);
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** An event alarm as Yamcs 5.13.7 announced it on 2026-12-13, whole in every message. */
const alarm = (notificationType: string, changed: object = {}) => ({
  type: "EVENT",
  triggerTime: "2026-10-29T23:46:53.810Z",
  id: { name: "probe", namespace: "/yamcs/event/ops" },
  seqNum: 6,
  severity: "WARNING",
  violations: 1,
  count: 1,
  notificationType,
  eventDetail: {
    triggerEvent: {
      source: "ops",
      generationTime: "2026-10-29T23:46:53.810Z",
      receptionTime: "2026-10-29T23:46:53.810Z",
      type: "probe",
      message: "Probe raised",
      severity: "WARNING",
    },
  },
  processOK: false,
  triggered: true,
  acknowledged: false,
  pending: false,
  ...changed,
});

/** Render the alarms on an open feed; returns how to announce one on either processor. */
async function begin() {
  let renders = 0;
  const { result } = renderHook(() => {
    renders += 1;
    return useAlarms();
  });
  const calls: Record<string, number> = {};
  act(() => {
    sockets[0].onopen?.();
    for (const request of sockets[0].requests("alarms")) {
      calls[String(request.options.processor)] = sockets[0].accept(request);
    }
  });
  await act(async () => vi.advanceTimersByTimeAsync(0));
  const announce = (data: object, processor = "realtime") =>
    act(() => sockets[0].say({ type: "alarms", call: calls[processor], data }));
  return { result, announce, renders: () => renders };
}

describe("the active alarms", () => {
  it("follow an alarm from raised to cleared without asking again", async () => {
    const { result, announce } = await begin();
    expect(result.current).toMatchObject({ alarms: [], lost: false });
    const only = () => result.current.alarms?.[0];

    announce(alarm("TRIGGERED"));
    expect(only()).toMatchObject({
      name: "/yamcs/event/ops/probe",
      processor: "realtime",
      level: "WARN",
      acknowledged: false,
    });
    announce(alarm("SEVERITY_INCREASED", { severity: "CRITICAL" }));
    expect(only()?.level).toBe("ALARM");
    announce(alarm("SHELVED", { shelveInfo: { shelveExpiration: "2026-12-13T19:08:59.535Z" } }));
    expect(only()?.shelvedUntil).toBe("2026-12-13T19:08:59.535Z");
    announce(alarm("UNSHELVED"));
    expect(only()?.shelvedUntil).toBeNull();
    announce(alarm("ACKNOWLEDGED", { acknowledged: true }));
    expect(only()?.acknowledged).toBe(true);
    announce(alarm("RTN", { acknowledged: true, processOK: true }));
    expect(only()?.outOfLimits).toBe(false);
    expect(result.current.alarms).toHaveLength(1);
    announce(alarm("CLEARED", { acknowledged: true, processOK: true }));

    expect(result.current.alarms).toEqual([]);
    expect(fetched).toHaveBeenCalledTimes(2);
  });

  it("hold the alarms of a Dump beside the live ones", async () => {
    const { result, announce } = await begin();

    announce(alarm("TRIGGERED"));
    announce(alarm("TRIGGERED"), "dump");
    expect(result.current.alarms?.map((each) => each.processor)).toEqual(["realtime", "dump"]);
    announce(alarm("CLEARED"));

    expect(result.current.alarms?.map((each) => each.processor)).toEqual(["dump"]);
  });

  it("tell two alarms of one event apart by their number", async () => {
    const { result, announce } = await begin();

    announce(alarm("TRIGGERED"));
    announce(alarm("TRIGGERED", { seqNum: 7 }));
    announce(alarm("CLEARED"));

    expect(result.current.alarms?.map((each) => each.seqNum)).toEqual([7]);
  });

  it("draw nothing again for a message that changes nothing shown", async () => {
    const { announce, renders } = await begin();
    announce(alarm("TRIGGERED"));
    const before = renders();

    announce(alarm("VALUE_UPDATED", { count: 2, violations: 2 }));

    expect(renders()).toBe(before);
  });

  it("are lost while Yamcs is silent", async () => {
    const { result, announce } = await begin();
    announce(alarm("TRIGGERED"));

    await act(async () => vi.advanceTimersByTimeAsync(3000));

    expect(result.current.lost).toBe(true);
    expect(result.current.alarms).toHaveLength(1);
  });
});
