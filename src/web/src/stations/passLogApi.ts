import type { MissionAddresses } from "../mission/missionAddresses";

/** The Ground Station Emulator's pass log, the newest Pass first. */
export function passLogUrl(addresses: MissionAddresses): string {
  return `${addresses.stations}/passes`;
}

/** A finished Pass at one station, from the pass log (D14). */
export type LoggedPass = {
  station_id: string;
  station_name: string;
  aos: string;
  /** For a cut Pass, the last position before the emulator stopped. */
  los: string;
  frames_received: number;
  frames_lost: number;
  command_frames_sent: number;
  /** The highest downlink Link margin at any position of the Pass. */
  best_link_margin_db: number;
  /** Null for a receive-only station. */
  best_uplink_margin_db: number | null;
  /** Null for a station without S-band; absent from a pass log from before S-band. */
  best_sband_margin_db?: number | null;
  /** True when the emulator stopped during the Pass. */
  cut: boolean;
};

function isLoggedPass(value: unknown): value is LoggedPass {
  const logged = value as LoggedPass | null;
  return (
    typeof logged?.station_id === "string" &&
    typeof logged.station_name === "string" &&
    !Number.isNaN(Date.parse(logged.aos)) &&
    !Number.isNaN(Date.parse(logged.los)) &&
    typeof logged.frames_received === "number" &&
    typeof logged.frames_lost === "number" &&
    typeof logged.command_frames_sent === "number" &&
    typeof logged.best_link_margin_db === "number" &&
    (logged.best_uplink_margin_db === null || typeof logged.best_uplink_margin_db === "number") &&
    typeof logged.cut === "boolean"
  );
}

/** Check the emulator's `/passes` answer. */
export function parsePassLog(body: unknown): LoggedPass[] {
  if (!Array.isArray(body) || !body.every(isLoggedPass)) throw new Error("Not a pass log answer");
  return body;
}
