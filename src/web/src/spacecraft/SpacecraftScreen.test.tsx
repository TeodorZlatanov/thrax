import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { ActiveAlarms } from "../alarms/useAlarms";
import { BALKAN_2, type Spacecraft } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { FleetContext } from "../mission/useFleet";
import { SpacecraftScreen } from "./SpacecraftScreen";

const BALKAN_1: Spacecraft = {
  ...BALKAN_2,
  noradId: 62611,
  name: "BALKAN-1-SIM",
  colour: "pink",
  model: "16U",
  yamcsInstance: "thrax-62611",
  mission: "live-62611",
  canRetire: true,
  automaticPasses: true,
};
const GONE: Spacecraft = {
  ...BALKAN_1,
  noradId: 69903,
  name: "BALKAN-3-SIM",
  mission: "live-69903",
  retiredAt: "2026-12-18T00:00:00Z",
};

let yamcsProblem: string | null;
let simulatorUp: boolean;
let saves: boolean;
let watchdogsUp: boolean;
let refusal: string;
let switched: unknown[];

beforeEach(() => {
  vi.useFakeTimers();
  yamcsProblem = null;
  simulatorUp = true;
  saves = true;
  watchdogsUp = true;
  refusal = "";
  switched = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/fd/fleet/62611/automatic-passes" && init?.method === "PUT") {
        switched.push(JSON.parse(String(init.body)));
        return saves ? Response.json({}) : Response.json({ detail: refusal }, { status: 409 });
      }
      if (url.includes("/fleet-status")) {
        return Response.json([
          { norad_id: 62611, ready: yamcsProblem === null, problem: yamcsProblem },
        ]);
      }
      if (url === "/api/ops/watchdogs" && watchdogsUp) {
        return Response.json([
          { mission: "live-62611", known: true, runs_out_at: "1970-01-01T09:30:00Z" },
        ]);
      }
      if (url.includes("/api/sim/62611") && !simulatorUp) return new Response("", { status: 502 });
      if (url.includes("/api/sim/") || url.includes("/health") || url.includes("/contact")) {
        return Response.json({});
      }
      return new Response("", { status: 503 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const NO_ALARMS: ActiveAlarms = {
  alarms: [],
  lost: false,
  unread: new Set(),
  unheard: new Set(),
  missions: [BALKAN_2, BALKAN_1].map(spacecraftAddresses),
};

function screenWith(lost: boolean, onOpenLogbook: () => void) {
  const fleet = {
    spacecraft: [BALKAN_2, BALKAN_1, GONE],
    lost,
    activate: vi.fn(),
    arrival: null,
    arrived: () => {},
    refresh: () => {},
  };
  return (
    <FleetContext value={fleet}>
      <SpacecraftScreen
        alarms={NO_ALARMS}
        nowMs={0}
        stations={[]}
        onOpenLogbook={onOpenLogbook}
        onOpenOverview={() => {}}
      />
    </FleetContext>
  );
}

let rerenderWithFleet: (lost: boolean) => void;

function show(onOpenLogbook = vi.fn()) {
  const { rerender } = render(screenWith(false, onOpenLogbook));
  rerenderWithFleet = (lost) => rerender(screenWith(lost, onOpenLogbook));
  return onOpenLogbook;
}
const card = () => within(screen.getByRole("article", { name: "BALKAN-1-SIM" }));
const settle = (ms = 0) => act(async () => vi.advanceTimersByTimeAsync(ms));

it("says why a step failed, and that Thrax keeps trying", async () => {
  yamcsProblem = "Yamcs can't be read (Connection refused)";
  show();
  expect(card().queryByRole("list")).toBeNull();
  await settle();

  expect(card().getByText(/Connection refused.*Thrax keeps trying/)).toBeTruthy();
  expect(card().getByRole<HTMLButtonElement>("button", { name: /Work with/ }).disabled).toBe(true);
});

it("keeps a flying spacecraft workable when one of its services stops answering", async () => {
  show();
  await settle();
  expect(card().getByText("No alarms")).toBeTruthy();

  simulatorUp = false;
  await settle(3000);

  expect(card().getByText("Not responding: Simulator. Retrying.")).toBeTruthy();
  expect(card().getByRole<HTMLButtonElement>("button", { name: /Work with/ }).disabled).toBe(false);
});

it("opens a retired spacecraft's own Logbook", () => {
  const opened = show();

  fireEvent.click(screen.getByRole("button", { name: "Open Logbook", hidden: true }));

  expect(opened).toHaveBeenCalledWith("live-69903");
});

it("turns a spacecraft's Automatic Passes off, and says it is flown by hand", async () => {
  show();
  await settle();
  const automatic = card().getByRole<HTMLInputElement>("switch", {
    name: "Automatic Passes for BALKAN-1-SIM",
  });
  expect(automatic.checked).toBe(true);
  expect(card().queryByText(/Last Automatic Pass/)).toBeNull();
  await settle(3000);
  expect(automatic.getAttribute("aria-describedby")).toBeTruthy();
  expect(card().getByText("Last Automatic Pass unknown · Retrying.")).toBeTruthy();

  fireEvent.click(automatic);
  await settle();

  expect(switched).toEqual([{ on: false }]);
  expect(automatic.checked).toBe(false);
  expect(card().getByText("You fly this spacecraft by hand")).toBeTruthy();
});

it("puts the switch back, with Flight Dynamics' reason, when it can't be saved", async () => {
  saves = false;
  refusal = "BALKAN-1-SIM is retired.";
  show();
  await settle();
  const automatic = card().getByRole<HTMLInputElement>("switch", {
    name: "Automatic Passes for BALKAN-1-SIM",
  });

  fireEvent.click(automatic);
  await settle();

  expect(automatic.checked).toBe(true);
  expect(card().getByText("BALKAN-1-SIM is retired.")).toBeTruthy();
});

it("drops a save's reason once Flight Dynamics answers again", async () => {
  saves = false;
  refusal = "Couldn't reach Flight Dynamics. Try again.";
  show();
  await settle();
  fireEvent.click(card().getByRole("switch", { name: "Automatic Passes for BALKAN-1-SIM" }));
  await settle();
  expect(card().getByText(refusal)).toBeTruthy();

  rerenderWithFleet(true);
  rerenderWithFleet(false);

  expect(card().queryByText(refusal)).toBeNull();
});

it("says when the watchdog runs out, in amber when it is soon", async () => {
  show();
  await settle();

  const line = card().getByText("Watchdog").nextElementSibling;
  expect(line?.textContent).toBe("Runs out in 9 h 30 min · 1 Jan 09:30 UTC");
  expect(line?.className).toContain("warning-text");
});

it("says the watchdog isn't known while ops doesn't answer", async () => {
  watchdogsUp = false;
  show();
  await settle();
  expect(card().getByText("Watchdog").nextElementSibling?.textContent).toBe("—");

  await settle(4000);
  expect(card().getByText("Not known · Retrying.")).toBeTruthy();
});
