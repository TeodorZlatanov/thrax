import { BALKAN_2, type Spacecraft, type SpacecraftIdentity } from "./fleetApi";

/**
 * Where one mission's services answer: a spacecraft's Live Mission, or a Scenario run's second
 * set. The ops service is shared and tells the missions apart by `mission`.
 */
export type MissionAddresses = {
  /** The Simulator's base path, such as "/api/sim/69024". */
  sim: string;
  /** Flight Dynamics' base path, such as "/api/fd/69024". */
  flightDynamics: string;
  /** The Ground Station Emulator's base path, such as "/api/stations/69024". */
  stations: string;
  /** The mission's Yamcs instance; every mission shares the one Yamcs at `/yamcs`. */
  yamcsInstance: string;
  /** The ops service's tag for the mission: "live", "live-62611", or a Scenario run's id. */
  mission: string;
  /** Which spacecraft flies it. */
  spacecraft: SpacecraftIdentity;
};

/** One spacecraft's Live Mission's services. */
export function spacecraftAddresses(spacecraft: Spacecraft): MissionAddresses {
  const { noradId, name, colour, model, hasImager, yamcsInstance, mission } = spacecraft;
  return {
    sim: `/api/sim/${noradId}`,
    flightDynamics: `/api/fd/${noradId}`,
    stations: `/api/stations/${noradId}`,
    yamcsInstance,
    mission,
    spacecraft: { noradId, name, colour, model, hasImager },
  };
}

/** BALKAN-2-SIM's Live Mission's services. */
export const LIVE_ADDRESSES: MissionAddresses = spacecraftAddresses(BALKAN_2);

/**
 * A Scenario run's services: one second set, which serves whichever run is going. Every Scenario
 * flies BALKAN-2-SIM.
 */
export function scenarioAddresses(runId: number): MissionAddresses {
  return {
    sim: "/api/scenario/sim",
    flightDynamics: "/api/scenario/fd",
    stations: "/api/scenario/stations",
    yamcsInstance: "thrax-scenario",
    mission: String(runId),
    spacecraft: LIVE_ADDRESSES.spacecraft,
  };
}

/** Whether these are a spacecraft's Live Mission's, not a Scenario run's. */
export function isLive(addresses: MissionAddresses): boolean {
  return addresses.mission.startsWith("live");
}

/**
 * An ops service address kept to the mission's records: `mission` is appended to whatever query
 * `url` already has. The ops service reads a missing `mission` as BALKAN-2-SIM's Live Mission's,
 * so every Logbook, Procedure, run and Anomaly address goes through here to never fall back
 * silently.
 */
export function opsMissionUrl(addresses: Pick<MissionAddresses, "mission">, url: string): string {
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}${new URLSearchParams({ mission: addresses.mission }).toString()}`;
}

/**
 * The records one shift reads together: every spacecraft's on the Live Missions, and a Scenario
 * run's own during one.
 */
export function shiftRecords(addresses: MissionAddresses): Pick<MissionAddresses, "mission"> {
  return isLive(addresses) ? { mission: "fleet" } : addresses;
}
