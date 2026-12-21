import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES, type MissionAddresses } from "../mission/missionAddresses";
import { MissionAddressesContext } from "../mission/useMissionAddresses";
import type { PassesAnswer } from "../passes/passesApi";
import type { Poll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { type FakeSocket, stubSockets } from "../yamcsFeed/fakeSocket";
import { Attitude } from "./Attitude";

const NOW = "2026-12-21T09:44:00.000Z";

let sockets: FakeSocket[];
/** The browser's kept preferences; jsdom gives a test page none of its own. */
let kept: Map<string, string>;
let opened: string[];

// The view's own part of the app is large: loaded once here, it is there at once in each test.
beforeAll(() => import("../spacecraftView/scene/loadScene"), 30_000);

beforeEach(() => {
  kept = new Map();
  opened = [];
  // jsdom has no canvas to draw on, which the view logs as it says so on the screen.
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.useFakeTimers({ now: Date.parse(NOW) });
  sockets = stubSockets();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal(
    "ResizeObserver",
    class {
      private readonly tell: (entries: { contentRect: { width: number } }[]) => void;
      constructor(tell: (entries: { contentRect: { width: number } }[]) => void) {
        this.tell = tell;
      }
      observe() {
        this.tell([{ contentRect: { width: 900 } }]);
      }
      disconnect() {}
    },
  );
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => kept.set(key, value),
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.endsWith("/clock")) {
        return new Response(JSON.stringify({ utc: NOW, day_of_year: 355, mode: "live" }));
      }
      if (url.includes("/archive/thrax/commands?")) {
        return new Response(JSON.stringify({ commands: [COMMAND] }));
      }
      return new Response(url.includes("/passes?") ? "[]" : "{}");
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

const poll = <T,>(latest: T): Poll<T> => ({
  latest,
  waitingSinceMs: null,
  checkedAtMs: Date.parse(NOW),
});
const CONTACT = {
  kind: "contact",
  utc: NOW,
  links: [{ station_id: "plana", station_name: "Plana" }],
  prime: "plana",
  uplink_station: "plana",
} as unknown as Contact;
const PASSES = {
  kind: "passes",
  passes: [
    {
      id: "plana-1",
      station_id: "plana",
      aos: "2026-12-21T09:40:00Z",
      los: "2026-12-21T09:50:00Z",
      maintenance: null,
    },
  ],
} as unknown as PassesAnswer;
const COMMAND = {
  id: "1-nadir",
  commandName: "/BALKAN2/ADCS_MODE",
  generationTime: "2026-12-21T09:42:00.000Z",
  assignments: [{ name: "mode", value: { type: "STRING", stringValue: "NADIR" }, userInput: true }],
  attr: [
    { name: "Acknowledge_Sent_Status", value: { type: "STRING", stringValue: "OK" } },
    {
      name: "Acknowledge_Sent_Time",
      value: { type: "TIMESTAMP", stringValue: "2026-12-21T09:42:00.000Z" },
    },
  ],
};

/** The screen in a Pass over Plana, in a browser that can't draw in 3D, as jsdom can't. */
async function open(addresses: MissionAddresses = LIVE_ADDRESSES) {
  render(
    <MissionAddressesContext.Provider value={addresses}>
      <Attitude
        passes={poll(PASSES)}
        stations={[]}
        contact={poll(CONTACT)}
        eclipses={[]}
        greying={{ emulatorLost: false }}
        nowMs={Date.parse(NOW)}
        onOpenCommand={(id) => opened.push(id)}
        onOpenCommanding={() => opened.push("commanding")}
      />
    </MissionAddressesContext.Provider>,
  );
  // The answers first, then the words, which are read again a few times a second.
  await act(() => vi.advanceTimersByTimeAsync(500));
  await act(() => vi.advanceTimersByTimeAsync(500));
}

it("says it can't draw, and still shows the words, the Pass and the dials", async () => {
  await open();

  expect(screen.getByText(/can't draw the 3D view/)).toBeTruthy();
  expect(screen.getByText("No Telemetry yet")).toBeTruthy();
  const pass = screen.getByRole("region", { name: "The Pass" });
  expect(within(pass).getByText("AOS PLANA")).toBeTruthy();
  expect(within(pass).getByText("09:50:00")).toBeTruthy();
  expect(screen.getAllByRole("figure")).toHaveLength(3);
});

it("swaps the cameras by the control and by the small picture, and remembers", async () => {
  await open();
  const pressed = (name: string) =>
    screen.getByRole("button", { name }).getAttribute("aria-pressed");
  expect(pressed("Around")).toBe("true");

  fireEvent.click(screen.getByRole("button", { name: "Swap to From the Sun" }));
  expect(pressed("From the Sun")).toBe("true");
  expect(screen.getByRole("button", { name: "Swap to Around" })).toBeTruthy();

  cleanup();
  await open();
  expect(pressed("From the Sun")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Around" }));
  expect(pressed("Around")).toBe("true");
});

it("offers the Imager camera only where there is an imager, and keeps the choice", async () => {
  await open();
  fireEvent.click(screen.getByRole("button", { name: "Imager" }));
  expect(screen.getByRole("button", { name: "Swap to Around" })).toBeTruthy();

  cleanup();
  const blind = { ...LIVE_ADDRESSES.spacecraft, hasImager: false };
  await open({ ...LIVE_ADDRESSES, spacecraft: blind });
  expect(screen.queryByRole("button", { name: "Imager" })).toBeNull();
  expect(screen.getByRole("button", { name: "Around" }).getAttribute("aria-pressed")).toBe("true");

  cleanup();
  await open();
  expect(screen.getByRole("button", { name: "Imager" }).getAttribute("aria-pressed")).toBe("true");
});

it("opens Commanding on a Command chosen from the Pass line", async () => {
  await open();
  act(() => sockets.at(-1)?.open());
  await act(() => vi.advanceTimersByTimeAsync(300));

  fireEvent.click(screen.getByRole("button", { name: /ADCS_MODE NADIR, sent 09:42:00/ }));

  expect(opened).toEqual(["1-nadir"]);
});
