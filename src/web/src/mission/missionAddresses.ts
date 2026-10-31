/**
 * Where one mission's services answer: the Live Mission's, or a Scenario run's second set. The
 * ops service is shared and tells the missions apart by `mission`.
 */
export type MissionAddresses = {
  /** The Simulator's base path, such as "/api/sim". */
  sim: string;
  /** Flight Dynamics' base path, such as "/api/fd". */
  flightDynamics: string;
  /** The Ground Station Emulator's base path, such as "/api/stations". */
  stations: string;
  /** The mission's Yamcs instance; every mission shares the one Yamcs at `/yamcs`. */
  yamcsInstance: string;
  /** The ops service's tag for the mission: "live", or a Scenario run's id. */
  mission: string;
};

/** The Live Mission's services. */
export const LIVE_ADDRESSES: MissionAddresses = {
  sim: "/api/sim",
  flightDynamics: "/api/fd",
  stations: "/api/stations",
  yamcsInstance: "thrax",
  mission: "live",
};

/** A Scenario run's services: one second set, which serves whichever run is going. */
export function scenarioAddresses(runId: number): MissionAddresses {
  return {
    sim: "/api/scenario/sim",
    flightDynamics: "/api/scenario/fd",
    stations: "/api/scenario/stations",
    yamcsInstance: "thrax-scenario",
    mission: String(runId),
  };
}

/**
 * An ops service address kept to the mission's records: `mission` is appended to whatever query
 * `url` already has. The ops service reads a missing `mission` as the Live Mission's, so every
 * Logbook, Procedure, run and Anomaly address goes through here to never fall back silently.
 */
export function opsMissionUrl(addresses: MissionAddresses, url: string): string {
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}${new URLSearchParams({ mission: addresses.mission }).toString()}`;
}
