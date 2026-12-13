import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  COMMAND_HISTORY,
  NEXT_PASS_QUEUE,
  VERIFICATION_REPORTS,
} from "../commanding/commandingApi";
import { LIVE_ADDRESSES, scenarioAddresses } from "../mission/missionAddresses";
import { MissionAddressesContext } from "../mission/useMissionAddresses";
import { FakeSocket } from "./fakeSocket";
import { useYamcsRecord } from "./useYamcsRecord";

let sockets: FakeSocket[];
/** What Yamcs answers the next reads with, by a part of the address; an address not here fails. */
let answers: Record<string, object>;
let fetched: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.useFakeTimers();
  sockets = [];
  answers = {};
  vi.stubGlobal(
    "WebSocket",
    class extends FakeSocket {
      constructor() {
        super();
        sockets.push(this);
      }
    },
  );
  fetched = vi.fn(async (url: string) => {
    const found = Object.entries(answers).find(([part]) => url.includes(part));
    return found ? Response.json(found[1]) : new Response("Not ready", { status: 503 });
  });
  vi.stubGlobal("fetch", fetched);
});
afterEach(() => {
  cleanup();
  // The feed outlives a screen for a moment; let it close before the next test.
  vi.advanceTimersByTime(10_000);
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

// A SET_MODE as Yamcs 5.13.7 sent it on 2026-12-13: whole at first, then only what changed.
const ABOUT = {
  id: "1793317641192-172.26.0.7-186967195",
  commandName: "/BALKAN2/SET_MODE",
  generationTime: "2026-10-29T23:46:44.192Z",
};
const ISSUED = {
  ...ABOUT,
  sequenceNumber: 186967195,
  attr: [{ name: "username", value: { type: "STRING", stringValue: "guest" } }],
  assignments: [
    { name: "service", value: { type: "UINT32", uint32Value: 8 }, userInput: false },
    { name: "mode", value: { type: "STRING", stringValue: "SAFE" }, userInput: true },
  ],
};
const status = (name: string, stringValue: string) => ({
  ...ABOUT,
  attr: [{ name, value: { type: "STRING", stringValue } }],
});
const PENDING = status("Verifier_Completion_Status", "PENDING");
const COMPLETED = status("Verifier_Completion_Status", "OK");

/** Let answered reads and their state changes settle. */
const settle = () => act(async () => vi.advanceTimersByTimeAsync(0));
const pass = (ms: number) => act(async () => vi.advanceTimersByTimeAsync(ms));

/** Hold the next read back until the returned function answers it. */
function answerLater(): (response: Response) => void {
  const waiting: ((response: Response) => void)[] = [];
  fetched.mockImplementation(() => new Promise<Response>((resolve) => waiting.push(resolve)));
  return (response) => waiting.at(-1)?.(response);
}

/** Open the newest socket; returns how to announce a change on its subscription to `topic`. */
async function open(topic: string) {
  const socket = sockets.at(-1)!;
  act(() => socket.onopen?.());
  let call = 0;
  act(() => {
    call = socket.accept(socket.requests(topic)[0]);
  });
  return (data: object) => act(() => socket.say({ type: topic, call, data }));
}

describe("the command history", () => {
  it("shows each step of a Command as Yamcs announces it, without reading again", async () => {
    answers = { "/commands": {} };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    const announce = await open("commands");
    await settle();
    expect(result.current).toMatchObject({ latest: [], lost: false });

    announce(ISSUED);
    announce(PENDING);
    expect(result.current.latest?.[0].attributes.Verifier_Completion_Status).toBe("PENDING");
    announce(COMPLETED);

    expect(result.current.latest).toEqual([
      {
        id: ABOUT.id,
        name: "SET_MODE",
        generationMs: Date.parse(ABOUT.generationTime),
        arguments: [{ name: "mode", value: "SAFE" }],
        attributes: { username: "guest", Verifier_Completion_Status: "OK" },
      },
    ]);
    expect(fetched).toHaveBeenCalledTimes(1);
  });

  it("keeps what is announced while the history is being read", async () => {
    const answer = answerLater();
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    const announce = await open("commands");
    announce(COMPLETED);
    expect(result.current.latest).toBeNull();

    answer(Response.json({ commands: [ISSUED] }));
    await settle();

    expect(result.current.latest).toHaveLength(1);
    expect(result.current.latest?.[0]).toMatchObject({
      arguments: [{ name: "mode", value: "SAFE" }],
      attributes: { Verifier_Completion_Status: "OK" },
    });
  });

  it("reads it again after a break too short to be shown", async () => {
    answers = { "/commands": { commands: [ISSUED] } };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    await open("commands");
    await settle();

    answers = { "/commands": { commands: [{ ...ISSUED, attr: COMPLETED.attr }] } };
    act(() => sockets[0].drop());
    await pass(1000);
    expect(result.current.lost).toBe(false);
    await open("commands");
    await settle();

    expect(result.current.latest?.[0].attributes.Verifier_Completion_Status).toBe("OK");
  });

  it("is lost while Yamcs is silent, keeping what it knew", async () => {
    answers = { "/commands": { commands: [ISSUED] } };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    await open("commands");
    await settle();

    await pass(3000);

    expect(result.current.lost).toBe(true);
    expect(result.current.latest).toHaveLength(1);
  });

  it("stays lost after an interruption until the history is read again", async () => {
    answers = { "/commands": { commands: [ISSUED] } };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    await open("commands");
    await settle();
    await pass(4000);
    expect(result.current.lost).toBe(true);

    const answer = answerLater();
    await open("commands");
    expect(result.current.lost).toBe(true);
    answer(Response.json({ commands: [ISSUED] }));
    await settle();

    expect(result.current.lost).toBe(false);
  });

  it("ignores a read answered after Yamcs went silent", async () => {
    const answer = answerLater();
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    await open("commands");
    await pass(2900);
    expect(result.current.lost).toBe(true);

    answer(Response.json({ commands: [ISSUED] }));
    await settle();

    expect(result.current.lost).toBe(true);
  });

  it("is lost while the archive can't be read, and asks until it can", async () => {
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    await open("commands");
    for (let second = 0; second < 3; second++) {
      act(() => sockets[0].tick());
      await pass(1000);
    }
    expect(result.current).toMatchObject({ latest: null, lost: true });

    answers = { "/commands": { commands: [ISSUED] } };
    act(() => sockets[0].tick());
    await pass(1000);

    expect(result.current.lost).toBe(false);
    expect(result.current.latest).toHaveLength(1);
  });

  it("leaves out a change to a Command older than the history", async () => {
    answers = { "/commands": {} };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    const announce = await open("commands");
    await settle();

    announce(COMPLETED);

    expect(result.current.latest).toEqual([]);
  });

  it("reads the whole history when a change can't be read", async () => {
    answers = { "/commands": {} };
    const { result } = renderHook(() => useYamcsRecord(COMMAND_HISTORY));
    const announce = await open("commands");
    await settle();

    answers = { "/commands": { commands: [ISSUED] } };
    announce({ id: 3 });
    await settle();

    expect(result.current).toMatchObject({ latest: [{ id: ABOUT.id }], lost: false });
  });

  it("never shows one mission's Commands on another", async () => {
    answers = { "archive/thrax/commands": { commands: [ISSUED] } };
    let addresses = LIVE_ADDRESSES;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <MissionAddressesContext value={addresses}>{children}</MissionAddressesContext>
    );
    const { result, rerender } = renderHook(() => useYamcsRecord(COMMAND_HISTORY), { wrapper });
    const announceLive = await open("commands");
    await settle();
    expect(result.current.latest).toHaveLength(1);

    addresses = scenarioAddresses(7);
    rerender();
    expect(result.current.latest).toBeNull();
    announceLive(COMPLETED);
    expect(result.current.latest).toBeNull();

    answers = { "archive/thrax-scenario/commands": { commands: [{ ...ISSUED, id: "the run's" }] } };
    act(() => {
      sockets[0].accept(sockets[0].requests("commands").at(-1)!);
    });
    await settle();
    expect(result.current.latest?.map((command) => command.id)).toEqual(["the run's"]);
  });
});

describe("the next-pass queue", () => {
  const event = (type: string, data: object) => ({ type, data });
  const LATER = { ...ISSUED, id: "later", generationTime: "2026-10-29T23:50:00.000Z" };

  it("gains a Command put in it, and loses one released or rejected", async () => {
    answers = { "/queues/next-pass": { commands: [LATER] } };
    const { result } = renderHook(() => useYamcsRecord(NEXT_PASS_QUEUE));
    const announce = await open("queue-events");
    await settle();
    const held = () => result.current.latest?.map((command) => command.id);

    announce(event("COMMAND_ADDED", ISSUED));
    expect(held()).toEqual([ABOUT.id, "later"]);
    expect(result.current.latest?.[0].values).toEqual({ mode: "SAFE" });
    announce(event("COMMAND_SENT", LATER));
    expect(held()).toEqual([ABOUT.id]);
    announce(event("COMMAND_REJECTED", ISSUED));
    expect(held()).toEqual([]);
  });

  it("holds a Command once when the read and the event both have it", async () => {
    const answer = answerLater();
    const { result } = renderHook(() => useYamcsRecord(NEXT_PASS_QUEUE));
    const announce = await open("queue-events");
    announce(event("COMMAND_ADDED", ISSUED));

    answer(Response.json({ commands: [ISSUED] }));
    await settle();

    expect(result.current.latest).toHaveLength(1);
  });
});

describe("the verification reports", () => {
  // An acceptance report as Yamcs 5.13.7 sent it on 2026-12-13, about sequence 4.
  const REPORT = {
    name: "/BALKAN2/verification_report",
    generationTime: "2026-10-29T23:46:44.710Z",
    receptionTime: "2026-10-29T23:46:45.001Z",
    binary: "CGTBlgASIAEBAZYAAFgOnXa1uxhkwAA0nw==",
    seqCount: 140820886,
  };

  it("gains each report as it comes down, once", async () => {
    answers = { "/packets": {} };
    const { result } = renderHook(() => useYamcsRecord(VERIFICATION_REPORTS));
    const announce = await open("containers");
    await settle();

    announce(REPORT);
    announce(REPORT);

    expect(result.current.latest).toEqual([
      {
        subtype: 1,
        apid: 100,
        sequenceCount: 0,
        reason: null,
        generationMs: Date.parse(REPORT.generationTime),
      },
    ]);
  });
});
