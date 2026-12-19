import { createContext, useContext, useMemo } from "react";

import { BALKAN_2, type Spacecraft } from "./fleetApi";
import type { PlotRange } from "../telemetry/plotRange";
import { isLive, type MissionAddresses, spacecraftAddresses } from "./missionAddresses";
import { useMissionAddresses } from "./useMissionAddresses";

/** What a screen opens on after the Active spacecraft changed to show it. */
export type Arrival = {
  /** The run S10 opens on. */
  procedureRun?: number;
  /** The range S3 plots. */
  plotRange?: PlotRange | null;
};

/** The fleet, and which spacecraft this browser window works with. */
export type Fleet = {
  /** Every spacecraft, retired ones too, in the order they were added. */
  spacecraft: readonly Spacecraft[];
  /** Flight Dynamics isn't answering, so the fleet may be out of date. */
  lost: boolean;
  /** Make a spacecraft the Active spacecraft of this window. Every screen starts over on it. */
  activate: (noradId: number, arrival?: Arrival) => void;
  /** What the screens should open on, after `activate` was given one; null once they have. */
  arrival: Arrival | null;
  /** Say the screens have opened on the arrival, so a later remount doesn't again. */
  arrived: () => void;
  /** Read the fleet again now, as after adding or retiring one. */
  refresh: () => void;
};

/** Outside a provider BALKAN-2-SIM flies alone, so a screen renders bare in a test. */
export const FleetContext = createContext<Fleet>({
  spacecraft: [BALKAN_2],
  lost: false,
  activate: () => {},
  arrival: null,
  arrived: () => {},
  refresh: () => {},
});

/** The fleet, and changing the Active spacecraft. */
export function useFleet(): Fleet {
  return useContext(FleetContext);
}

/** The spacecraft that haven't been retired. */
export function flyingOf(fleet: Pick<Fleet, "spacecraft">): Spacecraft[] {
  return fleet.spacecraft.filter((each) => each.retiredAt === null);
}

/**
 * The missions one shift watches together: every flying spacecraft's Live Mission, or during a
 * Scenario run, and on a past run's records, that run alone.
 */
export function useShiftMissions(): MissionAddresses[] {
  const addresses = useMissionAddresses();
  const { spacecraft } = useFleet();
  return useMemo(
    () => (isLive(addresses) ? flyingOf({ spacecraft }).map(spacecraftAddresses) : [addresses]),
    [addresses, spacecraft],
  );
}

/** The spacecraft a record belongs to, by its mission; null for a Scenario run's. */
export function spacecraftOf(fleet: Pick<Fleet, "spacecraft">, mission: string): Spacecraft | null {
  return fleet.spacecraft.find((each) => each.mission === mission) ?? null;
}
