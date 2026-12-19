import type { GroundStation, MaintenanceWindow } from "../orbit/flightDynamicsApi";
import { formatLatitude, formatLongitude } from "../orbit/formatPosition";
import type { PassesAnswer, PassSummary, SkyPathPoint } from "../passes/passesApi";
import {
  formatGreyedReason,
  greyedReason,
  type GreyingContext,
  usablePasses,
} from "../passes/passGreying";
import { formatCountdown, formatPassTime, nextPass } from "../passes/passTimes";
import type { Contact, NoSband, StationLink } from "../telemetry/contactApi";
import { stationStatus, stationStatusLine, type StationStatusKind } from "./stationStatus";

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
  /** Null for a receive-only station. */
  uplink: { linkMargin: string; marginState: MarginState; commandFrames: string } | null;
  /** S-band this Pass: its margin and Frames, or why none comes. */
  sband:
    | { kind: "heard"; linkMargin: string; marginState: MarginState; frames: string }
    | { kind: "none"; text: string };
};

/** What a card shows of the link: live during contact, the last Pass's totals after LOS, or nothing. */
export type CardLinkView = LiveLinkView | { kind: "totals"; text: string } | { kind: "idle" };

/**
 * A card's next-pass lines, or one line saying why there are none. `greyed` is the station's own
 * next pass when it is greyed: "14:02 UTC pass: Maintenance until 14:30 UTC". The lines then give
 * the next usable pass after it.
 */
export type NextPassView =
  | { kind: "pass"; aos: string; countdown: string; maxElevation: string; greyed: string | null }
  | { kind: "none"; text: string; greyed: string | null };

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

/** One maintenance window as a card lists it. */
export type MaintenanceWindowView = {
  /** "29 Oct 09:30–12:00 UTC", or with both dates when it runs past midnight. */
  when: string;
  reason: string;
  running: boolean;
};

/** A card's maintenance line: the windows in the next 7 days, or why there are none. */
export type MaintenanceLineView =
  | { kind: "planned"; windows: MaintenanceWindowView[] }
  | { kind: "none"; text: "No maintenance planned" };

/** How far ahead a card lists maintenance windows. */
export const MAINTENANCE_AHEAD_MS = 7 * 24 * 60 * 60 * 1000;

/** One Ground Stations card. */
export type StationCardView = {
  stationId: string;
  name: string;
  location: string;
  status: StationStatusKind;
  /** "Offline until 14:00 UTC" while a Scenario run has the station out; null otherwise. */
  outage: string | null;
  prime: boolean;
  /** Commands go up through this station: the UPLINK chip. */
  uplink: boolean;
  /** The station has no transmitter, so the card says "Receive only". */
  receiveOnly: boolean;
  /** The station can receive S-band: the S-BAND chip. */
  sband: boolean;
  maintenance: MaintenanceLineView;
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
  | {
      kind: "cards";
      cards: StationCardView[];
      /** Every station is Offline; each card says why. */
      emulatorLost: boolean;
      /** The header line: "5 online · 1 maintenance · receiving via PLANA". */
      summary: string;
    };

/** The inputs to `groundStationsView`, as the app's polls hold them. */
export type GroundStationsInputs = {
  stations: readonly GroundStation[];
  stationsStatus: "loading" | "loaded" | "unavailable";
  passes: PassesAnswer | null;
  passesLost: boolean;
  contact: Contact | null;
  contactLost: boolean;
  /** The passes in progress whose station serves another spacecraft, as greying takes them. */
  servingOther?: GreyingContext["servingOther"];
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
    uplink: link.uplink && {
      linkMargin: `${formatWithMinus(link.uplink.link_margin_db, 1)} dB`,
      marginState: marginState(link.uplink.link_margin_db),
      commandFrames: `${link.uplink.command_frames_sent.toLocaleString("en-GB")} sent`,
    },
    sband: sbandView(link),
  };
}

const NO_SBAND: Record<NoSband, string> = {
  "transmitter-off": "Transmitter off",
  "below-margin": "Below the link margin",
};

/** A link's S-band this Pass: its margin and Frames, or why none comes. */
export function sbandView(link: StationLink): LiveLinkView["sband"] {
  const sband = link.sband;
  if (!sband) return { kind: "none", text: "Not an S-band station" };
  if (sband.no_sband !== null) {
    const margin = `${formatWithMinus(sband.link_margin_db, 1)} dB`;
    return { kind: "none", text: `${NO_SBAND[sband.no_sband]} · margin ${margin}` };
  }
  return {
    kind: "heard",
    linkMargin: `${formatWithMinus(sband.link_margin_db, 1)} dB`,
    marginState: marginState(sband.link_margin_db),
    frames: `${sband.frames_received.toLocaleString("en-GB")} received · ${sband.frames_lost.toLocaleString("en-GB")} lost`,
  };
}

function commandFramesSent(count: number): string {
  return `${count.toLocaleString("en-GB")} Command ${count === 1 ? "Frame" : "Frames"} sent`;
}

function cardLink(contact: Contact | null, stationId: string): CardLinkView {
  if (contact === null) return { kind: "idle" };
  const link = contact.links.find((candidate) => candidate.station_id === stationId);
  if (link) return liveLinkView(link);
  const last = contact.last_passes.find((pass) => pass.station_id === stationId);
  if (last) {
    const received = last.frames_received.toLocaleString("en-GB");
    const downlink = `${received} ${last.frames_received === 1 ? "frame" : "frames"}, ${last.frames_lost.toLocaleString("en-GB")} lost`;
    return {
      kind: "totals",
      text:
        last.command_frames_sent > 0
          ? `${downlink} · ${commandFramesSent(last.command_frames_sent)}`
          : downlink,
    };
  }
  return { kind: "idle" };
}

function firstPassStillToEnd(
  passes: readonly PassSummary[],
  stationId: string,
  nowMs: number,
): PassSummary | null {
  return (
    passes.find((pass) => pass.station_id === stationId && Date.parse(pass.los) > nowMs) ?? null
  );
}

/** The station's first pass still to end when it is greyed, as its line reads; null otherwise. */
function greyedPassLine(
  passes: readonly PassSummary[],
  stationId: string,
  nowMs: number,
  greying: GreyingContext,
): string | null {
  const first = firstPassStillToEnd(passes, stationId, nowMs);
  const reason = first ? greyedReason(first, greying) : null;
  if (first === null || reason === null) return null;
  const aos = formatPassTime(first.aos, nowMs).slice(0, -3);
  return `${aos} UTC pass: ${formatGreyedReason(reason, nowMs)}`;
}

function nextPassView(
  answer: PassesAnswer | null,
  stationId: string,
  nowMs: number,
  greying: GreyingContext,
): NextPassView {
  if (answer === null || answer.kind === "computing")
    return { kind: "none", text: "Predicting passes", greyed: null };
  if (answer.kind === "no_orbit_data") {
    return { kind: "none", text: "No orbit data yet", greyed: null };
  }
  const greyed = greyedPassLine(answer.passes, stationId, nowMs, greying);
  const next = nextPass(usablePasses(answer.passes, greying), nowMs, (id) => id === stationId);
  if (!next) {
    const text = greyed ? "No usable pass in the next 24 hours" : "No pass in the next 24 hours";
    return { kind: "none", text, greyed };
  }
  return {
    kind: "pass",
    aos: `${formatPassTime(next.aos, nowMs)} UTC`,
    countdown: `in ${formatCountdown(Date.parse(next.aos) - nowMs)}`,
    maxElevation: `${next.max_elevation_deg.toFixed(1)}°`,
    greyed,
  };
}

/**
 * The station's usable pass in progress at `nowMs`, or else its next usable one; null if neither
 * is listed. Greyed passes are left out, so the sky plot draws the pass the next-pass lines give.
 */
export function currentOrNextPass(
  answer: PassesAnswer | null,
  stationId: string,
  nowMs: number,
  greying: GreyingContext,
): PassSummary | null {
  if (answer?.kind !== "passes") return null;
  return firstPassStillToEnd(usablePasses(answer.passes, greying), stationId, nowMs);
}

/** The pass ids whose sky paths the cards draw: each station's current or next pass. */
export function skyPlotPassIds(
  answer: PassesAnswer | null,
  stations: readonly GroundStation[],
  nowMs: number,
  greying: GreyingContext,
): string[] {
  return stations.flatMap(
    (station) => currentOrNextPass(answer, station.id, nowMs, greying)?.id ?? [],
  );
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

function formatDayAndMinute(when: Date): string {
  const month = when.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${when.getUTCDate()} ${month} ${when.toISOString().slice(11, 16)}`;
}

/** A window's span in UTC: "29 Oct 09:30–12:00 UTC", or "30 Oct 22:00 – 31 Oct 02:30 UTC". */
export function formatWindowSpan(window: MaintenanceWindow): string {
  const start = new Date(window.start);
  const end = new Date(window.end);
  const sameDay = start.toISOString().slice(0, 10) === end.toISOString().slice(0, 10);
  return sameDay
    ? `${formatDayAndMinute(start)}–${end.toISOString().slice(11, 16)} UTC`
    : `${formatDayAndMinute(start)} – ${formatDayAndMinute(end)} UTC`;
}

/** The station's windows that haven't ended by `nowMs` and start in the next 7 days, in order. */
export function maintenanceLineView(station: GroundStation, nowMs: number): MaintenanceLineView {
  const windows = station.maintenance_windows
    .filter(
      (window) =>
        Date.parse(window.end) > nowMs && Date.parse(window.start) < nowMs + MAINTENANCE_AHEAD_MS,
    )
    .toSorted((first, second) => Date.parse(first.start) - Date.parse(second.start))
    .map((window) => ({
      when: formatWindowSpan(window),
      reason: window.reason,
      running: Date.parse(window.start) <= nowMs,
    }));
  return windows.length > 0
    ? { kind: "planned", windows }
    : { kind: "none", text: "No maintenance planned" };
}

/** The header line: each Station status that has stations, then the Prime station in contact. */
function summaryLine(statuses: readonly StationStatusKind[], primeName: string | null): string {
  if (statuses.some((status) => status === "unknown")) return `${statuses.length} stations`;
  const counts = (["online", "maintenance", "offline"] as const)
    .map((status) => [status, statuses.filter((each) => each === status).length] as const)
    .filter(([, count]) => count > 0)
    .map(([status, count]) => `${count} ${status}`);
  if (primeName) counts.push(`receiving via ${primeName.toUpperCase()}`);
  return counts.join(" · ");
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
  const greying = { emulatorLost: contactLost, servingOther: inputs.servingOther };
  const cards = stations.map((station): StationCardView => {
    const status = stationStatus(station.id, contact, contactLost);
    return {
      stationId: station.id,
      name: station.name,
      location: `${formatLatitude(station.location.latitude_deg)}, ${formatLongitude(station.location.longitude_deg)}`,
      status: status.kind,
      outage: status.kind === "offline" && status.until ? stationStatusLine(status, nowMs) : null,
      prime: knownContact?.prime === station.id,
      uplink: knownContact?.uplink_station === station.id,
      receiveOnly: station.uhf_transmit === null,
      sband: Boolean(station.sband_receive),
      maintenance: maintenanceLineView(station, nowMs),
      nextPass: nextPassView(passes, station.id, nowMs, greying),
      predictionsPaused: passesLost,
      link: cardLink(knownContact, station.id),
      skyPlot: skyPlotView(
        currentOrNextPass(passes, station.id, nowMs, greying),
        skyPaths,
        knownContact?.links.find((link) => link.station_id === station.id),
        nowMs,
      ),
    };
  });
  const primeName =
    knownContact?.links.find((link) => link.station_id === knownContact.prime)?.station_name ??
    null;
  return {
    kind: "cards",
    cards,
    emulatorLost: contactLost,
    summary: summaryLine(
      cards.map((card) => card.status),
      primeName,
    ),
  };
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
