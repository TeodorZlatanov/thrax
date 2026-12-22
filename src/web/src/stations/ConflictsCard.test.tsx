import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { BALKAN_2, type Spacecraft } from "../mission/fleetApi";
import { FleetContext } from "../mission/useFleet";
import { ConflictsCard } from "./ConflictsCard";
import type { StationConflict } from "./conflictsApi";

const BALKAN_1: Spacecraft = {
  ...BALKAN_2,
  noradId: 62611,
  name: "BALKAN-1-SIM",
  yamcsInstance: "thrax-62611",
  mission: "live-62611",
};
const NOW_MS = Date.parse("2026-12-19T12:00:00Z");
const at = (minutes: number) => new Date(NOW_MS + minutes * 60_000).toISOString();

const conflict = (index: number): StationConflict => {
  const start = 60 * (index + 1);
  const side = (spacecraft: number, aos: number) => ({
    spacecraft,
    passId: `${spacecraft}-${index}`,
    aos: at(aos),
    los: at(aos + 8),
    maxElevationDeg: 40,
    nextAos: at(aos + 90),
  });
  return {
    id: `conflict-${index}`,
    stationId: "svalbard",
    overlapStart: at(start + 2),
    overlapEnd: at(start + 8),
    passes: [side(BALKAN_2.noradId, start), side(BALKAN_1.noradId, start + 2)],
    getsTheStation: BALKAN_2.noradId,
    chosenAt: null,
    fromPlan: false,
    settled: false,
  };
};

beforeEach(() => {
  // jsdom has no layout, so nothing scrolls.
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("", { status: 503 })),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function card(wanted: string | null) {
  const fleet = {
    spacecraft: [BALKAN_2, BALKAN_1],
    lost: false,
    activate: () => {},
    arrival: null,
    arrived: () => {},
    refresh: () => {},
  };
  return (
    <FleetContext value={fleet}>
      <ConflictsCard
        conflicts={{
          latest: Array.from({ length: 20 }, (_, index) => conflict(index)),
          waitingSinceMs: null,
          checkedAtMs: NOW_MS,
        }}
        stations={[]}
        nowMs={NOW_MS}
        wanted={wanted}
        onShown={() => {}}
        onChosen={() => {}}
        onPlanAll={() => {}}
      />
    </FleetContext>
  );
}

it("shows the next six conflicts, and the rest when asked", () => {
  render(card(null));
  expect(document.querySelectorAll(".conflict")).toHaveLength(6);

  fireEvent.click(screen.getByRole("button", { name: "Show all 20" }));

  expect(document.querySelectorAll(".conflict")).toHaveLength(20);
});

it("shows one asked for from a Pass, however far down it is", () => {
  render(card("conflict-15"));

  expect(document.querySelectorAll(".conflict")).toHaveLength(20);
});
