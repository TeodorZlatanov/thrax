import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { MissionAddressesContext } from "../mission/useMissionAddresses";
import type { Poll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { type FakeSocket, stubSockets } from "../yamcsFeed/fakeSocket";
import { Commanding } from "./Commanding";

/** What the browser asked for: "POST /yamcs/api/…", oldest first. */
let asked: string[];
/** The browser's kept preferences; jsdom gives a test page none of its own. */
let kept: Map<string, string>;
let sockets: FakeSocket[];
/** Whether the Command in the history never got its acceptance report. */
let timedOut: boolean;

const COMMAND_LIST = {
  commands: [
    {
      name: "PING",
      qualifiedName: "/BALKAN2/PING",
      shortDescription: "Ask BALKAN-2-SIM to answer, to check it is listening.",
      ancillaryData: { "Thrax:Group": { value: "TEST" } },
    },
  ],
};

const SENT = {
  id: "7-nadir",
  commandName: "/BALKAN2/ADCS_MODE",
  generationTime: "2026-12-21T09:42:00.000Z",
  assignments: [{ name: "mode", value: { type: "STRING", stringValue: "NADIR" }, userInput: true }],
  attr: [{ name: "Acknowledge_Sent_Status", value: { type: "STRING", stringValue: "OK" } }],
};

const NEVER_ACCEPTED = {
  name: "Verifier_Acceptance_Status",
  value: { type: "STRING", stringValue: "TIMEOUT" },
};

function answer(url: string): unknown {
  if (url.includes("/archive/thrax/commands?")) {
    const attr = timedOut ? [...SENT.attr, NEVER_ACCEPTED] : SENT.attr;
    return { commands: [{ ...SENT, attr }] };
  }
  if (url.includes("/mdb/")) return COMMAND_LIST;
  if (url.endsWith("/clock")) {
    return { utc: "2026-12-21T09:44:00+00:00", day_of_year: 355, mode: "live" };
  }
  if (url.includes("/realtime/commands/")) return { id: "1-ping" };
  return {};
}

// The view's own part of the app is large: loaded once here, it is there at once in each test.
beforeAll(() => import("../spacecraftView/scene/loadScene"), 30_000);

beforeEach(() => {
  asked = [];
  kept = new Map();
  // jsdom has no canvas to draw on, which the view logs as it says so on the screen.
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.useFakeTimers();
  sockets = stubSockets();
  timedOut = false;
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => kept.set(key, value),
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, { method = "GET" }: RequestInit = {}) => {
      asked.push(`${method} ${url}`);
      return new Response(JSON.stringify(answer(url)));
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.advanceTimersByTime(10_000);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const CONTACT: Poll<Contact> = {
  latest: {
    kind: "contact",
    utc: "2026-12-21T09:44:00Z",
    links: [{ station_id: "plana", station_name: "Plana" }],
    prime: "plana",
    uplink_station: "plana",
  } as unknown as Contact,
  waitingSinceMs: null,
  checkedAtMs: Date.parse("2026-12-21T09:44:00Z"),
};

/** Commanding in a Pass over Plana, in a browser that can't draw in 3D, as jsdom can't. */
async function open(commandToShow: string | null = null) {
  const shown = vi.fn();
  render(
    <MissionAddressesContext.Provider value={LIVE_ADDRESSES}>
      <Commanding
        passes={null}
        stations={[]}
        contact={CONTACT}
        nowMs={Date.parse("2026-12-21T09:44:00Z")}
        focusQueue={false}
        onQueueFocused={() => {}}
        commandToShow={commandToShow}
        onCommandShown={shown}
      />
    </MissionAddressesContext.Provider>,
  );
  await act(() => vi.advanceTimersByTimeAsync(500));
  return shown;
}

it("says it can't draw, and still sends and queues Commands", async () => {
  await open();
  expect(screen.getByText(/can't draw the 3D view/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: /PING/ }));
  const send = screen.getByRole<HTMLButtonElement>("button", { name: "Send to BALKAN-2-SIM" });
  expect(send.disabled).toBe(false);
  fireEvent.click(send);
  await act(() => vi.advanceTimersByTimeAsync(100));

  expect(asked).toContain("POST /yamcs/api/processors/thrax/realtime/commands/BALKAN2/PING");
  expect(asked.some((each) => each.startsWith("POST") && each.endsWith("1-ping:accept"))).toBe(
    true,
  );
});

it("sends nothing when a Command is only chosen", async () => {
  await open();

  fireEvent.click(screen.getByRole("button", { name: /PING/ }));
  await act(() => vi.advanceTimersByTimeAsync(1000));

  expect(asked.filter((each) => each.startsWith("POST"))).toEqual([]);
});

it("hides the view and brings it back, moving focus to the button that undoes it", async () => {
  await open();
  const view = () => screen.queryByRole("region", { name: "The spacecraft in 3D" });
  expect(view()).not.toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Hide the view" }));
  expect(view()).toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Show the view" }));

  fireEvent.click(screen.getByRole("button", { name: "Show the view" }));
  expect(view()).not.toBeNull();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Hide the view" }));
});

it("opens as it was left", async () => {
  kept.set("thrax.commanding.view", "hidden");
  await open();

  expect(screen.queryByRole("region", { name: "The spacecraft in 3D" })).toBeNull();
  expect(screen.getByRole("button", { name: /PING/ })).toBeTruthy();
});

it("offers Send again beside the view too, for a Command that timed out", async () => {
  timedOut = true;
  await open();
  act(() => sockets.at(-1)?.open());
  await act(() => vi.advanceTimersByTimeAsync(300));

  expect(screen.getByRole("button", { name: "Send again" })).toBeTruthy();
});

it("opens on the row of a Command chosen elsewhere, with focus there, once", async () => {
  const shown = await open("7-nadir");
  expect(shown).not.toHaveBeenCalled();

  act(() => sockets.at(-1)?.open());
  await act(() => vi.advanceTimersByTimeAsync(300));

  const toggle = screen.getByRole("button", { name: /ADCS_MODE sent 09:42:00/ });
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(toggle);
  expect(shown).toHaveBeenCalledOnce();
});
