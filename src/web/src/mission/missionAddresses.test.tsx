import { renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { LIVE_ADDRESSES, scenarioAddresses } from "./missionAddresses";
import { MissionAddressesProvider } from "./MissionAddressesProvider";
import { useMissionAddresses } from "./useMissionAddresses";

describe("the mission's addresses", () => {
  it("are the Live Mission's services and Yamcs instance", () => {
    expect(LIVE_ADDRESSES).toEqual({
      sim: "/api/sim",
      flightDynamics: "/api/fd",
      stations: "/api/stations",
      yamcsInstance: "thrax",
      mission: "live",
    });
  });

  it("are the second set of services for a Scenario run, tagged with its id", () => {
    expect(scenarioAddresses(7)).toEqual({
      sim: "/api/scenario/sim",
      flightDynamics: "/api/scenario/fd",
      stations: "/api/scenario/stations",
      yamcsInstance: "thrax-scenario",
      mission: "7",
    });
  });

  it("are the Live Mission's outside a provider", () => {
    expect(renderHook(() => useMissionAddresses()).result.current).toBe(LIVE_ADDRESSES);
  });

  it("are the provider's inside one", () => {
    const run = scenarioAddresses(3);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <MissionAddressesProvider addresses={run}>{children}</MissionAddressesProvider>
    );
    expect(renderHook(() => useMissionAddresses(), { wrapper }).result.current).toBe(run);
  });
});
