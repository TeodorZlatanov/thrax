import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { activeOf } from "./activeSpacecraft";
import { BALKAN_2, parseFleet, type Spacecraft } from "./fleetApi";
import { isLive, LIVE_ADDRESSES, scenarioAddresses, shiftRecords } from "./missionAddresses";
import { MissionFollower } from "./MissionFollower";
import { flyingOf, useFleet } from "./useFleet";
import { useMissionAddresses } from "./useMissionAddresses";

/** `GET /api/fd/fleet` as Flight Dynamics answered it on 2026-12-19. */
const RECORDED_FLEET = [
  {
    norad_id: 69024,
    name: "BALKAN-2-SIM",
    colour: "white",
    model: "6U",
    has_imager: true,
    yamcs_instance: "thrax",
    mission: "live",
    slot: 0,
    added_at: "2026-05-03T00:00:00Z",
    retired_at: null,
    can_retire: false,
    automatic_passes: false,
  },
  {
    norad_id: 62611,
    name: "BALKAN-1-SIM",
    colour: "pink",
    model: "16U",
    has_imager: true,
    yamcs_instance: "thrax-62611",
    mission: "live-62611",
    slot: 1,
    added_at: "2026-12-19T10:20:38.540533Z",
    retired_at: null,
    can_retire: true,
    automatic_passes: true,
  },
];

let fleet: object[];
let run: object | null;

beforeEach(() => {
  vi.useFakeTimers();
  sessionStorage.clear();
  fleet = RECORDED_FLEET;
  run = null;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => Response.json(url.endsWith("/fleet") ? fleet : run)),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** A screen with a half-filled form, and the buttons that change the Active spacecraft. */
function Probe() {
  const addresses = useMissionAddresses();
  const { spacecraft, activate } = useFleet();
  return (
    <>
      <output>{addresses.yamcsInstance}</output>
      <input aria-label="Command" defaultValue="" />
      {spacecraft.map((each) => (
        <button key={each.noradId} type="button" onClick={() => activate(each.noradId)}>
          {each.name}
        </button>
      ))}
    </>
  );
}

const settle = () => act(async () => vi.advanceTimersByTimeAsync(0));
const instance = () => screen.getByRole("status").textContent;

describe("the Active spacecraft", () => {
  it("starts as BALKAN-2-SIM and changes every screen's services", async () => {
    render(
      <MissionFollower>
        <Probe />
      </MissionFollower>,
    );
    await settle();
    expect(instance()).toBe("thrax");

    fireEvent.click(screen.getByRole("button", { name: "BALKAN-1-SIM" }));

    expect(instance()).toBe("thrax-62611");
  });

  it("clears a half-filled Command when it changes, so it never goes to another", async () => {
    render(
      <MissionFollower>
        <Probe />
      </MissionFollower>,
    );
    await settle();
    fireEvent.change(screen.getByLabelText("Command"), { target: { value: "SET_MODE" } });

    fireEvent.click(screen.getByRole("button", { name: "BALKAN-1-SIM" }));

    expect(screen.getByLabelText<HTMLInputElement>("Command").value).toBe("");
  });

  it("is kept through a reload, without showing BALKAN-2-SIM first", async () => {
    sessionStorage.setItem("thrax.activeSpacecraft", "62611");
    render(
      <MissionFollower>
        <Probe />
      </MissionFollower>,
    );

    expect(screen.queryByRole("status")).toBeNull();
    await settle();

    expect(instance()).toBe("thrax-62611");
  });

  it("never changes to a retired one, whose screens would be BALKAN-2-SIM's", async () => {
    fleet = [RECORDED_FLEET[0], { ...RECORDED_FLEET[1], retired_at: "2026-12-20T00:00:00Z" }];
    render(
      <MissionFollower>
        <Probe />
      </MissionFollower>,
    );
    await settle();
    fireEvent.change(screen.getByLabelText("Command"), { target: { value: "PING" } });

    fireEvent.click(screen.getByRole("button", { name: "BALKAN-1-SIM" }));

    expect(screen.getByLabelText<HTMLInputElement>("Command").value).toBe("PING");
    expect(sessionStorage.getItem("thrax.activeSpacecraft")).toBeNull();
  });

  it("waits for the fleet when Flight Dynamics is silent, unless BALKAN-2-SIM is asked for", async () => {
    sessionStorage.setItem("thrax.activeSpacecraft", "62611");
    vi.mocked(fetch).mockImplementation(async (url) => {
      if (String(url).endsWith("/fleet")) throw new TypeError("Failed to fetch");
      return Response.json(null);
    });
    render(
      <MissionFollower>
        <Probe />
      </MissionFollower>,
    );
    await act(async () => vi.advanceTimersByTimeAsync(6000));
    expect(screen.getByRole("status").textContent).toContain("the fleet isn't known");

    fireEvent.click(screen.getByRole("button", { name: "Work with BALKAN-2-SIM" }));

    expect(instance()).toBe("thrax");
  });

  it("goes back to BALKAN-2-SIM when it is retired", () => {
    const parsed = parseFleet(RECORDED_FLEET);
    const retired = parsed.map((each): Spacecraft =>
      each.noradId === 62611 ? { ...each, retiredAt: "2026-12-20T00:00:00Z" } : each,
    );

    expect(activeOf(parsed, 62611).name).toBe("BALKAN-1-SIM");
    expect(activeOf(retired, 62611)).toEqual(BALKAN_2);
    expect(flyingOf({ spacecraft: retired })).toHaveLength(1);
  });
});

describe("the fleet", () => {
  it("knows which spacecraft are flown by hand and which have Automatic Passes", () => {
    expect(parseFleet(RECORDED_FLEET).map((each) => each.automaticPasses)).toEqual([false, true]);
    expect(() => parseFleet([{ ...RECORDED_FLEET[0], automatic_passes: "on" }])).toThrow();
  });

  it("is refused when a colour or model isn't one the screens know", () => {
    expect(() => parseFleet([{ ...RECORDED_FLEET[0], colour: "red" }])).toThrow();
    expect(() => parseFleet([{ ...RECORDED_FLEET[0], model: "12U" }])).toThrow();
    expect(() => parseFleet([])).toThrow("Nothing is flying");
  });

  it("shares one shift's records on the Live Missions, and not a Scenario run's", () => {
    expect(shiftRecords(LIVE_ADDRESSES)).toEqual({ mission: "fleet" });
    expect(shiftRecords(scenarioAddresses(7)).mission).toBe("7");
    expect(isLive(scenarioAddresses(7))).toBe(false);
  });
});
