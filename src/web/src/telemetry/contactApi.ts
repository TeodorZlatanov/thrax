import { isMaintenanceWindow, type MaintenanceWindow } from "../orbit/flightDynamicsApi";

/** A station that can transmit, in contact: its uplink budget and the Command Frames it sent. */
export type UplinkLink = {
  eb_n0_db: number;
  link_margin_db: number;
  /** This Pass, lost ones included: the station can't tell which the spacecraft lost. */
  command_frames_sent: number;
};

/** Why no S-band comes down in an S-band Pass: the transmitter seems off, or the margin is short. */
export type NoSband = "transmitter-off" | "below-margin";

/** An S-band station in contact: its S-band link, and the S-band Frames it heard this Pass. */
export type SbandLink = {
  eb_n0_db: number;
  link_margin_db: number;
  frames_received: number;
  frames_lost: number;
  /** Why none comes down, or null while S-band does. */
  no_sband: NoSband | null;
};

/** A station in contact: its live links, and the Frames it has heard this Pass. */
export type StationLink = {
  station_id: string;
  station_name: string;
  elevation_deg: number;
  azimuth_deg: number;
  range_km: number;
  /** km/s, negative while the spacecraft approaches. */
  range_rate_km_s: number;
  /** Hz, positive while the spacecraft approaches. */
  doppler_shift_hz: number;
  path_loss_db: number;
  eb_n0_db: number;
  link_margin_db: number;
  frames_received: number;
  frames_lost: number;
  /** Null for a receive-only station. */
  uplink: UplinkLink | null;
  /** Null for a station that can't receive S-band; absent on answers from before S-band. */
  sband?: SbandLink | null;
};

/** A station's last Pass, kept from its LOS until its next AOS. */
export type LastPass = {
  station_id: string;
  los: string;
  frames_received: number;
  frames_lost: number;
  command_frames_sent: number;
};

/** A station's Station status as the emulator decides it, with the window that is running. */
export type StationStatusEntry = {
  station_id: string;
  status: "online" | "maintenance" | "offline";
  maintenance: MaintenanceWindow | null;
  /** When an outage ends, while a Scenario run has the station Offline; absent on older answers. */
  offline_until?: string | null;
  can_transmit: boolean;
  /** The spacecraft it serves now, by catalogue number; null when free, absent on older answers. */
  serving?: number | null;
};

/** The Ground Station Emulator's `/contact`: each live link, the Prime station, and the last Frame. */
export type Contact = {
  kind: "contact";
  utc: string;
  /** Catalogue order. */
  links: StationLink[];
  /** The station id Frames are forwarded through, or null when none is in contact. */
  prime: string | null;
  /** The station id Commands go up through, or null when no station that can transmit is in contact. */
  uplink_station: string | null;
  /** Command Frames dropped with no uplink station in contact, since the emulator started. */
  command_frames_dropped: number;
  last_passes: LastPass[];
  /** The last Frame forwarded, named by the Prime station it came through. */
  last_frame: { utc: string; station_id: string; station_name: string } | null;
  /** Every station, in catalogue order. */
  stations: StationStatusEntry[];
};

function isStationStatusEntry(value: unknown): value is StationStatusEntry {
  const entry = value as StationStatusEntry | null;
  return (
    typeof entry?.station_id === "string" &&
    typeof entry.can_transmit === "boolean" &&
    ((entry.status === "online" && entry.maintenance === null) ||
      (entry.status === "maintenance" && isMaintenanceWindow(entry.maintenance)) ||
      (entry.status === "offline" && typeof entry.offline_until === "string"))
  );
}

/** Check the emulator's `/contact` answer. */
export function parseContact(body: unknown): Contact {
  const contact = body as Contact | null;
  if (
    contact?.kind !== "contact" ||
    !Array.isArray(contact.links) ||
    !Array.isArray(contact.last_passes) ||
    !Array.isArray(contact.stations) ||
    !contact.stations.every(isStationStatusEntry) ||
    (contact.prime !== null && typeof contact.prime !== "string") ||
    (contact.uplink_station !== null && typeof contact.uplink_station !== "string") ||
    typeof contact.command_frames_dropped !== "number"
  ) {
    throw new Error("Not a contact answer");
  }
  if (Number.isNaN(Date.parse(contact.utc))) throw new Error("The contact answer has no time");
  return contact;
}

/** The name of the Prime station, or null when no station is in contact. */
export function primeStationName(contact: Contact): string | null {
  return contact.links.find((link) => link.station_id === contact.prime)?.station_name ?? null;
}
