import { describe, expect, it } from "vitest";

import { parseConflicts, type StationConflict } from "./conflictsApi";
import { conflictOf, conflictView, type Waiting } from "./conflictsView";
import { servingOther } from "./servingOther";

/** The first of `GET /api/stations/conflicts` as the emulator answered it on 2026-12-19. */
const [CONFLICT] = parseConflicts([
  {
    id: "62611-svalbard-20261219T184532Z-69024-svalbard-20261219T184733Z",
    station_id: "svalbard",
    overlap_start: "2026-12-19T18:47:33.155306Z",
    overlap_end: "2026-12-19T18:52:30.518587Z",
    passes: [
      {
        spacecraft: 62611,
        pass_id: "svalbard-20261219T184532Z",
        aos: "2026-12-19T18:45:32.631819Z",
        los: "2026-12-19T18:54:32.573225Z",
        max_elevation_deg: 76.7303818329714,
        next_aos: "2026-12-19T19:56:12.182600Z",
      },
      {
        spacecraft: 69024,
        pass_id: "svalbard-20261219T184733Z",
        aos: "2026-12-19T18:47:33.155306Z",
        los: "2026-12-19T18:52:30.518587Z",
        max_elevation_deg: 9.2,
        next_aos: "2026-12-19T23:56:12.182600Z",
      },
    ],
    gets_the_station: 62611,
    chosen_at: null,
    from_plan: false,
    settled: false,
  },
]);
const NOW = Date.parse("2026-12-19T17:47:33Z");
const NONE: Waiting = {
  commands: 0,
  fileDownlinks: 0,
  nextPassId: null,
};

const view = (conflict: StationConflict, waiting = NONE, nowMs = NOW) =>
  conflictView(conflict, {
    station: "Svalbard",
    nowMs,
    spacecraftOf: (noradId) => ({
      name: noradId === 69024 ? "BALKAN-2-SIM" : "BALKAN-1-SIM",
      colour: noradId === 69024 ? "white" : "pink",
    }),
    waitingOf: () => waiting,
  });

describe("a Station conflict", () => {
  it("says which Pass began first and what each side would lose", () => {
    const shown = view(CONFLICT, {
      commands: 2,
      fileDownlinks: 1,
      nextPassId: "svalbard-20261219T184532Z",
    });

    expect(shown.overlap).toBe("18:47:33 UTC · for 4 min 57 s");
    expect(shown.reason).toBe("BALKAN-1-SIM keeps the station: its Pass begins first");
    expect(shown.sides.map((side) => side.getsTheStation)).toEqual([true, false]);
    expect(shown.sides[0].costs).toEqual(["2 Commands wait for this Pass"]);
    // This side's Commands go up in an earlier Pass, so they aren't lost with this one.
    expect(shown.sides[1].commands).toBe("2, for an earlier Pass");
    expect(shown.sides[1].costs).toEqual(["Its next Pass is over 3 hours later"]);
  });

  it("says who chose, once the Operator has", () => {
    const chosen = { ...CONFLICT, getsTheStation: 69024, chosenAt: "2026-12-19T17:00:00Z" };

    expect(view(chosen).reason).toBe("You gave the station to BALKAN-2-SIM");
    expect(view({ ...chosen, fromPlan: true }).reason).toBe(
      "The approved plan gives the station to BALKAN-2-SIM",
    );
  });

  it("can't be changed once the overlap has begun, even before the emulator says so", () => {
    const begun = view(CONFLICT, NONE, Date.parse("2026-12-19T18:48:00Z"));

    expect(begun.settled).toBe(true);
    expect(begun.reason).toBe("BALKAN-1-SIM has the station until 18:54:32 UTC");
  });

  it("is found from either Pass, and from no other spacecraft's Pass of the same id", () => {
    expect(conflictOf([CONFLICT], 69024, "svalbard-20261219T184733Z")).toBe(CONFLICT);
    expect(conflictOf([CONFLICT], 62611, "svalbard-20261219T184733Z")).toBeNull();
  });
});

describe("a station serving another spacecraft", () => {
  const pass = {
    id: "one",
    station_id: "svalbard",
    aos: CONFLICT.overlapStart,
    los: CONFLICT.overlapEnd,
  };
  const passes = { kind: "passes", passes: [pass] } as never;
  const contact = (serving: number | null) =>
    ({ stations: [{ station_id: "svalbard", serving }] }) as never;
  const during = Date.parse("2026-12-19T18:50:00Z");
  const active = { noradId: 69024 };

  it("is named on the pass in progress, and on no other", () => {
    expect(servingOther(passes, contact(62611), [], active, during)).toEqual([
      ["one", "NORAD 62611"],
    ]);
    expect(servingOther(passes, contact(69024), [], active, during)).toEqual([]);
    expect(servingOther(passes, contact(null), [], active, during)).toEqual([]);
    expect(servingOther(passes, contact(62611), [], active, NOW)).toEqual([]);
  });
});
