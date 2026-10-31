import type { MaintenanceWindow } from "../orbit/flightDynamicsApi";
import { formatUntil } from "../passes/passGreying";
import type { Contact } from "../telemetry/contactApi";

/**
 * A station's Station status as the browser knows it. Offline is mostly concluded here: the Ground
 * Station Emulator isn't answering, so it holds for every station at once. In a Scenario run one
 * station can also be reported Offline, until an outage ends.
 */
export type StationStatusView =
  | { kind: "unknown" }
  | { kind: "online" }
  | { kind: "maintenance"; window: MaintenanceWindow }
  | { kind: "offline"; until?: string };

/** The Station status kinds, for what shows only the kind (a chip, a marker colour). */
export type StationStatusKind = StationStatusView["kind"];

/**
 * The station's status from the `/contact` poll: Offline while the poll is lost, unknown before
 * its first answer, and otherwise what the emulator reports in `stations`.
 */
export function stationStatus(
  stationId: string,
  contact: Contact | null,
  emulatorLost: boolean,
): StationStatusView {
  if (emulatorLost) return { kind: "offline" };
  const entry = contact?.stations.find((each) => each.station_id === stationId);
  if (!entry) return { kind: "unknown" };
  if (entry.status === "maintenance" && entry.maintenance) {
    return { kind: "maintenance", window: entry.maintenance };
  }
  if (entry.status === "offline" && entry.offline_until) {
    return { kind: "offline", until: entry.offline_until };
  }
  return { kind: "online" };
}

/** The status line on Orbit Tracking's station card, or null while the status is unknown. */
export function stationStatusLine(status: StationStatusView, nowMs: number): string | null {
  switch (status.kind) {
    case "unknown":
      return null;
    case "online":
      return "Online";
    case "maintenance":
      return `Maintenance until ${formatUntil(status.window.end, nowMs)}: ${status.window.reason}`;
    case "offline":
      return status.until
        ? `Offline until ${formatUntil(status.until, nowMs)}`
        : "Offline: the Ground Station Emulator isn't responding";
  }
}

/** The status colour each Station status takes, by the design brief's names; accent until known. */
export const STATION_STATUS_TONES: Record<
  StationStatusKind,
  "nominal" | "warning" | "alarm" | "info"
> = {
  unknown: "info",
  online: "nominal",
  maintenance: "warning",
  offline: "alarm",
};
