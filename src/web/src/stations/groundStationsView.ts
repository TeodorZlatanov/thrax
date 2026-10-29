import type { GroundStation } from "../orbit/flightDynamicsApi";
import { formatLatitude, formatLongitude } from "../orbit/formatPosition";
import type { PassesAnswer, PassSummary, SkyPathPoint } from "../passes/passesApi";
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

/** What a card's sky plot draws: the current or next pass, or an empty sky. */
export type SkyPlotView =
  | { kind: "empty"; description: string }
  | {
      kind: "pass";
      passId: string;
      /** Null until the pass detail has been fetched. */
      path: readonly SkyPathPoint[] | null;
      /** Between passes the next pass is drawn faded. */
      inProgress: boolean;
      /** The emulator's live azimuth and elevation during contact. */
      spacecraft: { azimuth_deg: number; elevation_deg: number } | null;
      /** The plot's text alternative: where the pass rises and sets, and how high it goes. */
      description: string;
    };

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
  skyPlot: SkyPlotView;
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
  /** Each fetched pass's sky path, by pass id. */
  skyPaths: ReadonlyMap<string, readonly SkyPathPoint[]>;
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

/** The station's pass in progress at `nowMs`, or else its next one; null if neither is listed. */
export function currentOrNextPass(
  answer: PassesAnswer | null,
  stationId: string,
  nowMs: number,
): PassSummary | null {
  if (answer?.kind !== "passes") return null;
  return (
    answer.passes.find((pass) => pass.station_id === stationId && Date.parse(pass.los) > nowMs) ??
    null
  );
}

/** The pass ids whose sky paths the cards draw: each station's current or next pass. */
export function skyPlotPassIds(
  answer: PassesAnswer | null,
  stations: readonly GroundStation[],
  nowMs: number,
): string[] {
  return stations.flatMap((station) => currentOrNextPass(answer, station.id, nowMs)?.id ?? []);
}

function skyPlotView(
  pass: PassSummary | null,
  skyPaths: ReadonlyMap<string, readonly SkyPathPoint[]>,
  link: StationLink | undefined,
  nowMs: number,
): SkyPlotView {
  if (pass === null) return { kind: "empty", description: "Sky plot: no pass to show" };
  const inProgress = Date.parse(pass.aos) <= nowMs;
  const highest = Math.round(pass.max_elevation_deg);
  return {
    kind: "pass",
    passId: pass.id,
    path: skyPaths.get(pass.id) ?? null,
    inProgress,
    spacecraft: link ? { azimuth_deg: link.azimuth_deg, elevation_deg: link.elevation_deg } : null,
    description: `${inProgress ? "Pass in progress" : "Next pass"} from ${pass.aos_compass} to ${pass.los_compass}, highest ${highest}°`,
  };
}

/** Decide every card on the Ground Stations screen, in catalogue order. */
export function groundStationsView(inputs: GroundStationsInputs): GroundStationsView {
  const { stations, stationsStatus, passes, passesLost, contact, contactLost, skyPaths, nowMs } =
    inputs;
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
    skyPlot: skyPlotView(
      currentOrNextPass(passes, station.id, nowMs),
      skyPaths,
      knownContact?.links.find((link) => link.station_id === station.id),
      nowMs,
    ),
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
