/** A station with BALKAN-2-SIM above its elevation mask. */
export type StationInView = { id: string; name: string; elevation_deg: number };

/** The Ground Station Emulator's `/contact`: who can hear the spacecraft, and the last Frame. */
export type Contact = {
  kind: "contact";
  utc: string;
  in_view: StationInView[];
  via: string | null;
  last_frame: { utc: string; station_id: string; station_name: string } | null;
};

/** Check the emulator's `/contact` answer. */
export function parseContact(body: unknown): Contact {
  const contact = body as Contact | null;
  if (contact?.kind !== "contact" || !Array.isArray(contact.in_view)) {
    throw new Error("Not a contact answer");
  }
  if (Number.isNaN(Date.parse(contact.utc))) throw new Error("The contact answer has no time");
  return contact;
}
