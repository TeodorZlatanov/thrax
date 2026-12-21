import type { HistoryRow } from "../commanding/commandingView";
import { formatUtcTime, type TelemetryView } from "../telemetry/telemetryView";
import type { TelemetrySnapshot } from "../telemetry/yamcsApi";
import { type OnboardOffset, utcFromOnboard } from "../telemetry/onboardTime";
import { type Moment, type Place, samePlace, type SpacecraftShape } from "./pictureApi";
import {
  angleDeg,
  ARRAYS_AXIS,
  attitudeFrom,
  IMAGER_AXIS,
  type Quaternion,
  toInertial,
  turnDeg,
  type Vec3,
} from "./rotation";

/** Nearer its asked attitude than this, a turn is done (Thrax assumption). */
export const SETTLED_WITHIN_DEG = 2.5;
/** No nearer over packets this far apart, the spacecraft is off its mode (Thrax assumption). */
export const STALLED_AFTER_MS = 30_000;
/** How long before a time-tagged Image NADIR turns for it. */
const TURNS_BEFORE_MS = 5 * 60_000;
/** The longest an Image sent now waits onboard for its turn. */
const IMAGE_WAIT_MS = 5 * 60_000;
/** An entry runs at the first tick after its time, so its report may be this late. */
const RUN_LATE_MS = 5000;

/** What the ADCS is doing, as Housekeeping names it. */
export type AdcsMode = "DETUMBLE" | "SUN" | "NADIR" | "TARGET";

/** The Command in the form, with whether every argument is valid. */
export type ChosenCommand = {
  name: string;
  values: Readonly<Record<string, string>>;
  valid: boolean;
};

/** Where TARGET would point for the chosen place, as far as Flight Dynamics has said. */
export type ChosenTarget =
  | { kind: "up"; attitude: Quaternion }
  /** Below the horizon. */
  | { kind: "below" }
  /** Not asked, not answered yet, or answered about another place. */
  | { kind: "unknown" };

/** One look at a turn: how far the newest packet was from what was asked of it then. */
export type Turn = {
  /** What is asked for, in a word or two; another one starts another turn. */
  goal: string;
  toGoDeg: number;
  /** The part of it that counts as a fault: in NADIR, the imager's own axis alone. */
  offDeg: number;
  packetMs: number;
  /** What was asked for; null where only the way to the Sun is known. */
  aim: Aim | null;
};

/** How a turn has gone so far: the nearest it has come to its goal, and in which packet. */
export type TurnProgress = { goal: string; nearestDeg: number; atMs: number };

/** Everything the picture is decided from. */
export type PictureInputs = {
  /** S3's own decision, so MEASURED means what S3 means by it. */
  telemetry: TelemetryView;
  /** The station Frames come through, "PLANA"; null outside a Pass. */
  station: string | null;
  /** "Next AOS PLANA in 1:23:45"; null while nothing says when that is. */
  next: string | null;
  shape: SpacecraftShape | null;
  /** Now; null without an orbit. */
  moment: Moment | null;
  /** When the newest packet was sampled, by the Sim Clock; null without an orbit. */
  packetMoment: Moment | null;
  /** Flight Dynamics' stretch has run out, so `moment` is where it ended. */
  positionHeld: boolean;
  /** The Sun's direction, which needs no orbit. */
  sunDirection: Vec3 | null;
  /** The place the moments' TARGET attitudes are for; null when none was asked about. */
  targetPlace: Place | null;
  /** How far the onboard clock is from the Sim Clock; null before it was measured. */
  offset: OnboardOffset | null;
  /** Newest first; null before Yamcs answers. */
  history: readonly HistoryRow[] | null;
  chosen: ChosenCommand | null;
  chosenTarget: ChosenTarget;
  progress: TurnProgress | null;
  /** When an Image was last known taken, by the Sim Clock; null when none is known. */
  lastImageAtMs: number | null;
  nowMs: number;
  /** When the newest packet was sampled, by the Sim Clock. */
  sampledMs: number;
};

/** The spacecraft as it is drawn, and how much of that is known. */
export type ShownSpacecraft =
  | { kind: "measured"; attitude: Quaternion }
  /** Turned as its last known mode asks. */
  | { kind: "expected"; attitude: Quaternion }
  /** Its last measured attitude: what its mode asks for now isn't known. */
  | { kind: "unknown"; attitude: Quaternion }
  /** No Telemetry has ever come down. */
  | { kind: "none" };

/** The whole picture, in attitudes and words; the drawing decides nothing. */
export type SpacecraftPicture = {
  spacecraft: ShownSpacecraft;
  /** The mode last heard; null before any Telemetry. */
  mode: AdcsMode | null;
  dashed: { kind: "preview" | "commanded"; attitude: Quaternion } | null;
  /** Beside the MEASURED or EXPECTED chip: where the Telemetry comes from, or its age. */
  source: string;
  /** What the spacecraft is doing, in one sentence. */
  headline: string;
  /** The numbers under it. */
  detail: string;
  /** What the chosen Command does or doesn't do; null while the form isn't filled in. */
  chosenNote: string | null;
  /** What is left of the turn the headline speaks of; null while it speaks of none. */
  toGoDeg: number | null;
  /** Between the arrays and the Sun; null in eclipse, or where the attitude isn't known. */
  sunAngleDeg: number | null;
  inEclipse: boolean;
  /** How fast it turns; null unless it is measured, since nothing on the ground can know it. */
  rateDegS: number | null;
  /** From the arrays, measured or expected; null when neither can be said. */
  generatedW: number | null;
  sbandOn: boolean;
  capturing: boolean;
};

const MODES: readonly AdcsMode[] = ["DETUMBLE", "SUN", "NADIR", "TARGET"];

function numberOf(snapshot: TelemetrySnapshot, name: string): number | null {
  const value = snapshot[name]?.value;
  return typeof value === "number" ? value : null;
}

/** How fast the newest packet says it turns, about all three axes. */
function bodyRateDegS(snapshot: TelemetrySnapshot): number {
  return Math.hypot(...["RATE_X", "RATE_Y", "RATE_Z"].map((name) => numberOf(snapshot, name) ?? 0));
}

/** The newest packet's attitude, or null when it has none. */
export function attitudeOf(snapshot: TelemetrySnapshot): Quaternion | null {
  const [w, x, y, z] = ["ATT_QW", "ATT_QX", "ATT_QY", "ATT_QZ"].map((name) => {
    return numberOf(snapshot, name);
  });
  if (w === null || x === null || y === null || z === null) return null;
  // Samples recorded before there was an attitude carry zeros.
  return Math.hypot(w, x, y, z) < 0.5 ? null : attitudeFrom([w, x, y, z]);
}

/** The mode last heard, or null when no packet has said. */
export function adcsModeOf(snapshot: TelemetrySnapshot): AdcsMode | null {
  return MODES.find((mode) => mode === snapshot.ADCS_MODE?.value) ?? null;
}

/** "42.70° N 23.32° E". */
export function formatPlace({ latitudeDeg, longitudeDeg }: Place): string {
  const latitude = `${Math.abs(latitudeDeg).toFixed(2)}° ${latitudeDeg < 0 ? "S" : "N"}`;
  const longitude = `${Math.abs(longitudeDeg).toFixed(2)}° ${longitudeDeg < 0 ? "W" : "E"}`;
  return `${latitude} ${longitude}`;
}

/** The place in an `ADCS_TARGET`'s arguments, or null when they aren't one. */
export function placeIn(values: Readonly<Record<string, string>>): Place | null {
  const [latitudeDeg, longitudeDeg] = [values.latitude, values.longitude].map((text) =>
    text === undefined || text.trim() === "" ? Number.NaN : Number(text),
  );
  return Math.abs(latitudeDeg) <= 90 && Math.abs(longitudeDeg) <= 180
    ? { latitudeDeg, longitudeDeg }
    : null;
}

/** When a time-tagged row runs, by the Sim Clock: the entry carries the onboard clock's time. */
function runsAt(row: HistoryRow, offset: OnboardOffset | null): number | null {
  return row.runAtMs === null ? null : utcFromOnboard(row.runAtMs, offset);
}

/** When a row's Command ran, or null when it hasn't, or nothing says that it did. */
function ranAt(row: HistoryRow, offset: OnboardOffset | null): number | null {
  const runsAtMs = runsAt(row, offset);
  if (runsAtMs !== null) return row.run?.endsWith("COMPLETED") ? runsAtMs : null;
  return row.stage === "COMPLETED" ? row.sentMs : null;
}

/** When a time-tagged row came due with no word yet on whether it ran; null when it didn't. */
function dueUnheardAt(
  row: HistoryRow,
  history: readonly HistoryRow[],
  offset: OnboardOffset | null,
  nowMs: number,
): number | null {
  const runsAtMs = runsAt(row, offset);
  const stored = row.stage === "COMPLETED" || row.stage === "ACCEPTED";
  if (runsAtMs === null || runsAtMs > nowMs || row.run !== null || !stored) return null;
  return takenOff(row, history) ? null : runsAtMs;
}

/**
 * Where TARGET points as far as the ground knows: the place of the newest `ADCS_TARGET` that ran.
 * Null when none is known, or when a later time-tagged one came due without its report.
 */
export function knownPlace(
  history: readonly HistoryRow[] | null,
  offset: OnboardOffset | null,
  nowMs: number,
): Place | null {
  let newest: { row: HistoryRow; atMs: number; heard: boolean } | null = null;
  for (const row of history ?? []) {
    if (row.command !== "ADCS_TARGET") continue;
    const unheardMs = dueUnheardAt(row, history ?? [], offset, nowMs);
    const atMs = unheardMs ?? ranAt(row, offset);
    if (atMs === null || atMs > nowMs || (newest !== null && atMs <= newest.atMs)) continue;
    newest = { row, atMs, heard: unheardMs === null };
  }
  return newest?.heard ? placeIn(newest.row.values) : null;
}

/** Whether a completed `SCHEDULE_DELETE` has taken this time-tagged row off the schedule. */
function takenOff(row: HistoryRow, history: readonly HistoryRow[]): boolean {
  return history.some(
    (other) =>
      other.command === "SCHEDULE_DELETE" &&
      other.stage === "COMPLETED" &&
      other.sentMs >= row.sentMs &&
      Number(other.values.entry_sequence_count) === row.sequenceCount,
  );
}

/**
 * Whether NADIR holds along the track for an Image, as far as the ground knows: an `IMG_CAPTURE`
 * is waiting for its turn, or a time-tagged one is due soon and the schedule will run it.
 */
export function imageExpected({
  history,
  snapshot,
  offset,
  lastImageAtMs,
  nowMs,
}: Pick<PictureInputs, "history" | "offset" | "lastImageAtMs" | "nowMs"> & {
  snapshot: TelemetrySnapshot;
}): boolean {
  const rows = history ?? [];
  return rows.some((row) => {
    if (row.command !== "IMG_CAPTURE" || !["ACCEPTED", "COMPLETED"].includes(row.stage)) {
      return false;
    }
    const runsAtMs = runsAt(row, offset);
    // An Image seen since it was asked for is this one: another is refused while it waits.
    const askedAtMs = runsAtMs === null ? row.sentMs : runsAtMs - RUN_LATE_MS;
    if (lastImageAtMs !== null && lastImageAtMs >= askedAtMs) return false;
    if (runsAtMs === null) return nowMs >= row.sentMs && nowMs - row.sentMs < IMAGE_WAIT_MS;
    return (
      snapshot.SCHEDULE_STATE?.value === "ENABLED" &&
      row.run === null &&
      runsAtMs - nowMs <= TURNS_BEFORE_MS &&
      nowMs - runsAtMs <= RUN_LATE_MS &&
      !takenOff(row, rows)
    );
  });
}

/** Where the mode asks the spacecraft to point, and at what. */
type Aim = {
  /** TARGET holds NADIR while its place is below the horizon. */
  holds: "SUN" | "NADIR" | "TARGET";
  attitude: Quaternion;
  /** For an Image, which NADIR turns along the track for. */
  forImage: boolean;
  /** TARGET's place, in sight or not. */
  place: Place | null;
};

type AimInputs = Pick<
  PictureInputs,
  "positionHeld" | "targetPlace" | "offset" | "history" | "lastImageAtMs" | "nowMs"
>;

/** What the mode asks for at `moment`; null where that isn't known. */
function aimAt(
  mode: AdcsMode,
  snapshot: TelemetrySnapshot,
  moment: Moment | null,
  inputs: AimInputs,
): Aim | null {
  if (!moment || mode === "DETUMBLE") return null;
  const { attitudes } = moment;
  const aim = { forImage: false, place: null };
  // The Sun hardly moves, so its attitude outlasts Flight Dynamics' stretch.
  if (mode === "SUN") return { ...aim, holds: "SUN", attitude: attitudes.sun };
  if (inputs.positionHeld) return null;
  if (mode === "NADIR") {
    const forImage = imageExpected({ ...inputs, snapshot });
    const attitude = forImage ? attitudes.nadirAlongTrack : attitudes.nadir;
    return { ...aim, holds: "NADIR", attitude, forImage };
  }
  const place = knownPlace(inputs.history, inputs.offset, inputs.nowMs);
  if (!place || !samePlace(place, inputs.targetPlace)) return null;
  return attitudes.target
    ? { ...aim, holds: "TARGET", attitude: attitudes.target, place }
    : { ...aim, holds: "NADIR", attitude: attitudes.nadir, place };
}

function goalOf({ holds, forImage, place }: Aim): string {
  if (holds === "TARGET" && place) return `TARGET ${formatPlace(place)}`;
  return forImage ? "NADIR for an Image" : holds;
}

/**
 * How far the newest packet was from what its mode asked for when it was sampled; null outside
 * live Telemetry, or where what the mode asks for isn't known.
 */
export function turnToGo(
  inputs: AimInputs &
    Pick<PictureInputs, "telemetry" | "packetMoment" | "sunDirection" | "sampledMs">,
): Turn | null {
  const { telemetry, packetMoment, sunDirection } = inputs;
  if (telemetry.kind !== "values" || !telemetry.receiving || telemetry.paused) return null;
  const { snapshot, packetMs } = telemetry;
  const mode = adcsModeOf(snapshot);
  const attitude = attitudeOf(snapshot);
  if (mode === null || attitude === null) return null;
  // By the Commands that had run by then, too: one sent since couldn't have turned it yet.
  const aim = aimAt(mode, snapshot, packetMoment, { ...inputs, nowMs: inputs.sampledMs });
  if (!aim) {
    // Without an orbit the Sun is still where it is.
    if (mode !== "SUN" || !sunDirection) return null;
    const toGoDeg = angleDeg(toInertial(attitude, ARRAYS_AXIS), sunDirection);
    return { goal: "SUN", toGoDeg, offDeg: toGoDeg, packetMs, aim: null };
  }
  const toGoDeg = turnDeg(attitude, aim.attitude);
  // Following the Sun about the imager's axis can lag by minutes around noon, which is NADIR at
  // work: only the imager's own axis can be off it.
  const offDeg =
    aim.holds === "NADIR"
      ? angleDeg(toInertial(attitude, IMAGER_AXIS), toInertial(aim.attitude, IMAGER_AXIS))
      : toGoDeg;
  return { goal: goalOf(aim), toGoDeg, offDeg, packetMs, aim };
}

/**
 * The turn's progress after one more look: the nearest so far, kept while the goal is the same.
 * A tenth of a degree is progress; less is the last digit of a packet.
 */
export function followTurn(
  before: TurnProgress | null,
  now: Pick<Turn, "goal" | "toGoDeg" | "packetMs">,
): TurnProgress {
  const nearer =
    before === null || before.goal !== now.goal || now.toGoDeg < before.nearestDeg - 0.1;
  return nearer ? { goal: now.goal, nearestDeg: now.toGoDeg, atMs: now.packetMs } : before;
}

/** What the last look saw of the imager, for `noticeImage`. */
export type ImagesSeen = { files: number | null; lastImageAtMs: number | null };

/** Notice an Image being taken: the imager is capturing, or the Payload Store gained a file. */
export function noticeImage(
  before: ImagesSeen,
  snapshot: TelemetrySnapshot,
  nowMs: number,
): ImagesSeen {
  const files = numberOf(snapshot, "PAYLOAD_FILES");
  const taken =
    snapshot.IMAGER_STATE?.value === "CAPTURING" ||
    (files !== null && before.files !== null && files > before.files);
  return { files: files ?? before.files, lastImageAtMs: taken ? nowMs : before.lastImageAtMs };
}

type Chosen = { attitude: Quaternion | null; note: string | null };

/** What the chosen Command would ask for, and what to say about it. */
function chosenEffect(inputs: PictureInputs, mode: AdcsMode | null): Chosen {
  const { chosen, moment, positionHeld, chosenTarget } = inputs;
  if (chosen === null || !chosen.valid) return { attitude: null, note: null };
  const nothing = (note: string): Chosen => ({ attitude: null, note });
  const turnsTo = (
    attitude: Quaternion | undefined,
    note: string | null = null,
    known = !positionHeld,
  ): Chosen =>
    attitude && known
      ? { attitude, note }
      : nothing("Where that would turn it isn't known without its position.");
  const asked = moment?.attitudes;
  const { name, values } = chosen;
  if (name === "ADCS_MODE" && values.mode === "DETUMBLE") {
    return nothing("DETUMBLE stops pointing, so there is no attitude to show.");
  }
  if (
    (name === "ADCS_MODE" && values.mode === "SUN") ||
    (name === "SET_MODE" && values.mode === "SAFE")
  ) {
    return turnsTo(asked?.sun, null, true);
  }
  if (name === "ADCS_MODE") return turnsTo(asked?.nadir);
  if (name === "ADCS_TARGET") {
    if (chosenTarget.kind === "unknown") return nothing("Waiting for Flight Dynamics to place it.");
    return chosenTarget.kind === "up"
      ? turnsTo(chosenTarget.attitude)
      : turnsTo(
          asked?.nadir,
          "That place is below the horizon. TARGET holds NADIR until it rises.",
        );
  }
  if (name === "IMG_CAPTURE" && mode === "NADIR") {
    return turnsTo(
      asked?.nadirAlongTrack,
      "In NADIR this first turns the spacecraft along its track.",
    );
  }
  return nothing(`${name} doesn't turn the spacecraft.`);
}

function powerText(watts: number | null): string {
  return watts === null ? "" : `${watts.toFixed(0)} W from the arrays`;
}

function joined(...parts: readonly (string | null)[]): string {
  return parts.filter(Boolean).join(" · ");
}

type Doing = Pick<SpacecraftPicture, "headline" | "detail" | "toGoDeg">;

/** The sentence for a measured spacecraft; the first rule that holds speaks. */
function doing(
  inputs: PictureInputs,
  snapshot: TelemetrySnapshot,
  mode: AdcsMode,
  turn: Turn | null,
): Doing {
  const { moment, positionHeld, progress } = inputs;
  const rate = bodyRateDegS(snapshot);
  const power = powerText(numberOf(snapshot, "SA_P"));
  const says = (headline: string, detail: string, toGoDeg: number | null = null): Doing => {
    return { headline, detail, toGoDeg };
  };
  if (mode === "DETUMBLE") {
    return says(
      "Tumbling. The magnetorquers are slowing it",
      `${rate.toFixed(1)} °/s. SUN takes over below 0.5 °/s`,
    );
  }
  if (snapshot.IMAGER_STATE?.value === "CAPTURING") return says("Taking an Image", power);
  if (!turn) {
    // The ground can't tell where it should point, so it gives the spacecraft's own word for it.
    const error = numberOf(snapshot, "POINT_ERR");
    const its = error === null ? null : `Pointing error ${error.toFixed(2)}°`;
    return says(`In ${mode}`, joined(its, power));
  }
  const { aim } = turn;
  const onto =
    mode === "SUN"
      ? "the Sun"
      : aim?.holds === "TARGET" && aim.place
        ? formatPlace(aim.place)
        : "the Earth below";
  if (turn.toGoDeg > SETTLED_WITHIN_DEG) {
    const stalled =
      progress !== null &&
      progress.goal === turn.goal &&
      turn.packetMs - progress.atMs >= STALLED_AFTER_MS;
    if (!stalled) {
      return says(
        aim?.forImage ? "Turning for an Image" : `Turning to ${onto}`,
        joined(`${turn.toGoDeg.toFixed(0)}° to go at ${rate.toFixed(2)} °/s`, power),
        turn.toGoDeg,
      );
    }
    if (turn.offDeg > SETTLED_WITHIN_DEG) {
      return says(`Off ${mode} by ${turn.offDeg.toFixed(0)}°`, power);
    }
  }
  const inEclipse = moment !== null && moment.inEclipse && !positionHeld;
  if (mode === "SUN") {
    return inEclipse
      ? says("In eclipse, holding SUN", "The battery carries the load")
      : says("Arrays on the Sun", power);
  }
  const waiting =
    aim?.holds === "NADIR" && aim.place ? `${formatPlace(aim.place)} is below the horizon` : null;
  return says(
    `Imager on ${onto}`,
    joined(waiting, inEclipse ? "In eclipse. The battery carries the load" : power),
  );
}

/** MEASURED or EXPECTED; null before any Telemetry, when there is no spacecraft to say it of. */
export function knowledgeOf(picture: SpacecraftPicture | null): "MEASURED" | "EXPECTED" | null {
  if (picture === null || picture.spacecraft.kind === "none") return null;
  return picture.spacecraft.kind === "measured" ? "MEASURED" : "EXPECTED";
}

/** Decide everything the 3D view shows and says. */
export function decidePicture(inputs: PictureInputs): SpacecraftPicture {
  const { telemetry, moment, shape, station } = inputs;
  const next = inputs.next ?? "";
  const snapshot = telemetry.kind === "values" ? telemetry.snapshot : null;
  const mode = snapshot && adcsModeOf(snapshot);
  const newest = snapshot && attitudeOf(snapshot);
  const effect = chosenEffect(inputs, mode);
  const inEclipse = moment?.inEclipse ?? false;
  if (telemetry.kind !== "values" || !snapshot || !newest || !mode) {
    return {
      spacecraft: { kind: "none" },
      mode: null,
      dashed: null,
      source: "",
      headline: "No Telemetry yet",
      detail: next,
      chosenNote: effect.note,
      toGoDeg: null,
      sunAngleDeg: null,
      inEclipse,
      rateDegS: null,
      generatedW: null,
      sbandOn: false,
      capturing: false,
    };
  }
  const aim = aimAt(mode, snapshot, moment, inputs);
  const measured = telemetry.receiving && !telemetry.paused;
  // Once the position has stopped, what the mode asked for last is still the best guess.
  const asked =
    aim ?? (measured ? null : aimAt(mode, snapshot, moment, { ...inputs, positionHeld: false }));
  const spacecraft: ShownSpacecraft = measured
    ? { kind: "measured", attitude: newest }
    : asked
      ? { kind: "expected", attitude: asked.attitude }
      : { kind: "unknown", attitude: newest };

  const sun = moment?.sunDirection ?? inputs.sunDirection;
  const sunAngleDeg =
    sun && !inEclipse && spacecraft.kind !== "unknown"
      ? angleDeg(toInertial(spacecraft.attitude, ARRAYS_AXIS), sun)
      : null;
  const turn = turnToGo(inputs);

  let words: Doing;
  let generatedW: number | null = null;
  if (measured) {
    generatedW = numberOf(snapshot, "SA_P");
    words = doing(inputs, snapshot, mode, turn);
  } else if (spacecraft.kind === "expected") {
    generatedW =
      shape && sunAngleDeg !== null
        ? shape.solarGenerationW * Math.max(0, Math.cos((sunAngleDeg * Math.PI) / 180))
        : 0;
    words = {
      headline: `In ${mode}, as last heard`,
      detail: joined(inEclipse ? "In eclipse" : `About ${generatedW.toFixed(0)} W expected`, next),
      toGoDeg: null,
    };
  } else {
    const rate = bodyRateDegS(snapshot).toFixed(1);
    words = {
      headline: "Where it points now isn't known",
      detail: joined(`It was turning at ${rate} °/s when last heard`, next),
      toGoDeg: null,
    };
  }

  const far = (from: Quaternion, to: Quaternion) => turnDeg(from, to) > SETTLED_WITHIN_DEG;
  // The Command just sent still stands in the form, so what the mode already asks for is commanded.
  const already = effect.attitude !== null && aim !== null && !far(effect.attitude, aim.attitude);
  // The packet's own measure, unless something else has been asked for since it was sampled.
  const leftToTurn = (now: Aim) =>
    turn?.goal === goalOf(now)
      ? turn.toGoDeg > SETTLED_WITHIN_DEG
      : far(spacecraft.attitude, now.attitude);
  const dashed =
    effect.attitude && !already && far(spacecraft.attitude, effect.attitude)
      ? ({ kind: "preview", attitude: effect.attitude } as const)
      : aim && measured && leftToTurn(aim)
        ? ({ kind: "commanded", attitude: aim.attitude } as const)
        : null;
  // As at the day and night line, where SUN and NADIR ask for much the same.
  const there = measured
    ? "The spacecraft already points that way."
    : "The spacecraft should already point that way.";
  return {
    spacecraft,
    mode,
    dashed,
    source: measured
      ? `Telemetry through ${station ?? "a station"}`
      : `Last Telemetry ${formatUtcTime(telemetry.packetMs)}`,
    ...words,
    chosenNote: effect.note ?? (effect.attitude && !dashed ? there : null),
    sunAngleDeg,
    inEclipse,
    rateDegS: measured ? bodyRateDegS(snapshot) : null,
    generatedW,
    sbandOn: measured && snapshot.SBAND_TX?.value === "ON",
    capturing: measured && snapshot.IMAGER_STATE?.value === "CAPTURING",
  };
}

/**
 * The picture once the position has stopped: a measured spacecraft stays as it stood over the Earth
 * it was over, since turning it on over an Earth that doesn't move would show a fault there isn't.
 * What is known of it, and what the form asks for, still change.
 */
export function stopPicture(before: SpacecraftPicture, now: SpacecraftPicture): SpacecraftPicture {
  const stays = before.spacecraft.kind === "measured" && now.spacecraft.kind === "measured";
  return {
    ...now,
    spacecraft: stays ? before.spacecraft : now.spacecraft,
    inEclipse: before.inEclipse,
  };
}
