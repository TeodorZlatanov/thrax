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

beforeEach(() => {
  vi.useFakeTimers();
  yamcsProblem = null;
  simulatorUp = true;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      if (url.includes("/fleet-status")) {
        return Response.json([
          { norad_id: 62611, ready: yamcsProblem === null, problem: yamcsProblem },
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

function show(onOpenLogbook = vi.fn()) {
  const fleet = {
    spacecraft: [BALKAN_2, BALKAN_1, GONE],
    lost: false,
    activate: vi.fn(),
    arrival: null,
    arrived: () => {},
    refresh: () => {},
  };
  render(
    <FleetContext value={fleet}>
      <SpacecraftScreen
        alarms={NO_ALARMS}
        nowMs={0}
        stations={[]}
        onOpenLogbook={onOpenLogbook}
        onOpenOverview={() => {}}
      />
    </FleetContext>,
  );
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
