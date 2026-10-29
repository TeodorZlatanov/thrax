import type { GroundStation } from "../orbit/flightDynamicsApi";
import { formatLatitude, formatLongitude } from "../orbit/formatPosition";
import type { PassesAnswer } from "../passes/passesApi";
import { formatCountdown, formatPassTime, nextPass } from "../passes/passTimes";
import type { Contact, StationLink } from "../telemetry/contactApi";

/** Below this Link margin (dB) the link is in WARN. */
export const MARGIN_WARN_BELOW_DB = 3;
/** Below this Link margin (dB) the link is in ALARM: Frames are being lost. */
export const MARGIN_ALARM_BELOW_DB = 0;

/** A Link margin's limit state. */
export type MarginState = "ok" | "warn" | "alarm";

/** A station's live link, each value formatted with its unit. */
export type LiveLinkView = {
  kind: "live";
  elevation: string;
  range: string;
  rangeRate: string;
  ebN0: string;
  linkMargin: string;
  marginState: MarginState;
  dopplerShift: string;
  frames: string;
};

/** What a card shows of the link: live during contact, the last Pass's totals after LOS, or nothing. */
export type CardLinkView = LiveLinkView | { kind: "totals"; text: string } | { kind: "idle" };

/** A card's next-pass lines, or one line saying why there are none. */
export type NextPassView =
  | { kind: "pass"; aos: string; countdown: string; maxElevation: string }
  | { kind: "none"; text: string };

/** One Ground Stations card. */
export type StationCardView = {
  stationId: string;
  name: string;
  location: string;
  prime: boolean;
  nextPass: NextPassView;
  /** Flight Dynamics isn't answering, so the next pass is greyed and may be out of date. */
  predictionsPaused: boolean;
  link: CardLinkView;
};

/** What the Ground Stations screen shows. */
export type GroundStationsView =
  | { kind: "loading" }
  | { kind: "no-stations" }
  | { kind: "cards"; cards: StationCardView[]; emulatorLost: boolean; primeName: string | null };

/** The inputs to `groundStationsView`, as the app's polls hold them. */
export type GroundStationsInputs = {
  stations: readonly GroundStation[];
  stationsStatus: "loading" | "loaded" | "unavailable";
  passes: PassesAnswer | null;
  passesLost: boolean;
  contact: Contact | null;
  contactLost: boolean;
  nowMs: number;
};

const MINUS = "−";

/** A signed number with a true minus sign and an explicit plus: "−5.82", "+7.81", "0.00". */
export function formatSigned(value: number, decimals: number): string {
  const text = Math.abs(value).toFixed(decimals);
  if (Number(text) === 0) return text;
  return `${value < 0 ? MINUS : "+"}${text}`;
}

/** A number that may be negative, with a true minus sign: "21.6", "−3.2". */
function formatWithMinus(value: number, decimals: number): string {
  const text = Math.abs(value).toFixed(decimals);
  return value < 0 && Number(text) !== 0 ? `${MINUS}${text}` : text;
}

/** The Link margin's limit state: WARN below 3 dB, ALARM below 0 dB. */
export function marginState(linkMarginDb: number): MarginState {
  if (linkMarginDb < MARGIN_ALARM_BELOW_DB) return "alarm";
  if (linkMarginDb < MARGIN_WARN_BELOW_DB) return "warn";
  return "ok";
}

/** A live link's values as the card shows them. */
export function liveLinkView(link: StationLink): LiveLinkView {
  return {
    kind: "live",
    elevation: `${link.elevation_deg.toFixed(1)}°`,
    range: `${Math.round(link.range_km).toLocaleString("en-GB")} km`,
    rangeRate: `${formatSigned(link.range_rate_km_s, 2)} km/s`,
    ebN0: `${formatWithMinus(link.eb_n0_db, 1)} dB`,
    linkMargin: `${formatWithMinus(link.link_margin_db, 1)} dB`,
    marginState: marginState(link.link_margin_db),
    dopplerShift: `${formatSigned(link.doppler_shift_hz / 1000, 2)} kHz`,
    frames: `${link.frames_received.toLocaleString("en-GB")} received · ${link.frames_lost.toLocaleString("en-GB")} lost`,
  };
}

function cardLink(contact: Contact | null, stationId: string): CardLinkView {
  if (contact === null) return { kind: "idle" };
  const link = contact.links.find((candidate) => candidate.station_id === stationId);
  if (link) return liveLinkView(link);
  const last = contact.last_passes.find((pass) => pass.station_id === stationId);
  if (last) {
    const received = last.frames_received.toLocaleString("en-GB");
    return {
      kind: "totals",
      text: `${received} ${last.frames_received === 1 ? "frame" : "frames"}, ${last.frames_lost.toLocaleString("en-GB")} lost`,
    };
  }
  return { kind: "idle" };
}

function nextPassView(answer: PassesAnswer | null, stationId: string, nowMs: number): NextPassView {
  if (answer === null || answer.kind === "computing")
    return { kind: "none", text: "Predicting passes" };
  if (answer.kind === "no_orbit_data") return { kind: "none", text: "No orbit data yet" };
  const next = nextPass(answer.passes, nowMs, (id) => id === stationId);
  if (!next) return { kind: "none", text: "No pass in the next 24 hours" };
  return {
    kind: "pass",
    aos: `${formatPassTime(next.aos, nowMs)} UTC`,
    countdown: `in ${formatCountdown(Date.parse(next.aos) - nowMs)}`,
    maxElevation: `${next.max_elevation_deg.toFixed(1)}°`,
  };
}

/** Decide every card on the Ground Stations screen, in catalogue order. */
export function groundStationsView(inputs: GroundStationsInputs): GroundStationsView {
  const { stations, stationsStatus, passes, passesLost, contact, contactLost, nowMs } = inputs;
  if (stations.length === 0) {
    return stationsStatus === "unavailable" ? { kind: "no-stations" } : { kind: "loading" };
  }
  if (contact === null && !contactLost) return { kind: "loading" };
  const knownContact = contactLost ? null : contact;
  const cards = stations.map((station): StationCardView => ({
    stationId: station.id,
    name: station.name,
    location: `${formatLatitude(station.location.latitude_deg)}, ${formatLongitude(station.location.longitude_deg)}`,
    prime: knownContact?.prime === station.id,
    nextPass: nextPassView(passes, station.id, nowMs),
    predictionsPaused: passesLost,
    link: cardLink(knownContact, station.id),
  }));
  const primeName =
    knownContact?.links.find((link) => link.station_id === knownContact.prime)?.station_name ??
    null;
  return { kind: "cards", cards, emulatorLost: contactLost, primeName };
}

/**
 * The notice for a Prime station that moved from one station to another between two `/contact`
 * answers, or null. The first Prime station of a Pass, after none, gets no notice.
 */
export function primeChangeNotice(previous: Contact | null, current: Contact): string | null {
  if (previous?.prime == null || current.prime === null || previous.prime === current.prime) {
    return null;
  }
  const name = current.links.find((link) => link.station_id === current.prime)?.station_name;
  return `Prime station: ${(name ?? current.prime).toUpperCase()}`;
}
