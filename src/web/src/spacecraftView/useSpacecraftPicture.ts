import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useSimClock } from "../clock/useSimClock";
import type { HistoryRow } from "../commanding/commandingView";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { imagesUrl, parseImages } from "../payload/payloadApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { type Contact, primeStationName } from "../telemetry/contactApi";
import {
  newestHousekeepingUrl,
  type OnboardOffset,
  parseOnboardOffset,
  utcFromOnboard,
} from "../telemetry/onboardTime";
import { nextAosText, telemetryView } from "../telemetry/telemetryView";
import { useCurrentValues } from "../telemetry/useCurrentValues";
import {
  type ChosenCommand,
  type ChosenTarget,
  decidePicture,
  followTurn,
  imageExpected,
  type ImagesSeen,
  knownPlace,
  noticeImage,
  type PictureInputs,
  placeIn,
  type SpacecraftPicture,
  stopPicture,
  type TurnProgress,
  turnToGo,
} from "./decidePicture";
import { halfSwathShare, imagerView, type ImagerView } from "./imagerView";
import { hearPacket, type HeardPacket, offsetFrom, sampledAt } from "./packetTime";
import {
  joinStretches,
  momentAt,
  parsePicture,
  type PictureAnswer,
  pictureUrl,
  type Place,
  samePlace,
  type SpacecraftShape,
  type Stretch,
} from "./pictureApi";
import { clockAt, readClock, type RunningClock } from "./runningClock";
import type * as Scene from "./scene/loadScene";
import type { SceneFrame, StationInView } from "./scene/SpacecraftScene";

/** An answer covers a minute of the browser's time, so this leaves two more tries before it ends. */
const PICTURE_POLL_MS = 20_000;
/** The onboard clock drifts by a second a day, and jumps only when a Command sets it. */
const OFFSET_POLL_MS = 5000;
/** `ops` catalogues an Image within 30 s of its report. */
const IMAGES_POLL_MS = 10_000;
/** As fast as anyone reads the words. */
const WORDS_EVERY_MS = 200;

/** What the picture is worked out from, besides what it asks for itself. */
export type SpacecraftPictureInputs = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  contact: Poll<Contact>;
  /** The Command history, newest first; null before Yamcs answers. */
  history: readonly HistoryRow[] | null;
  /** The Command in the form; null before one is chosen, or on a screen without a form. */
  chosen: ChosenCommand | null;
  nowMs: number;
};

/** The words "Over Estonia", and whether old elements make them doubtful. */
export type OverWords = { text: string; stale: boolean };

/** The picture as a screen shows it: its words now, and what the drawing asks for each frame. */
export type SpacecraftPictureView = {
  /** Null until the first clock reading. */
  picture: SpacecraftPicture | null;
  /** Null until the map has loaded, and without an orbit. */
  over: OverWords | null;
  /** What the imager looks at; null without an imager. */
  imager: ImagerView | null;
  /** What is missing, in one line; null while everything answers. */
  problem: string | null;
  shape: SpacecraftShape | null;
  frame: () => SceneFrame | null;
  /** Hears the drawing part of the app once it is here: it holds the map of countries. */
  mapLoaded: (module: typeof Scene) => void;
};

/** Everything that changes while the view is open, for the drawing loop to read. */
type Latest = {
  inputs: Pick<
    PictureInputs,
    "telemetry" | "station" | "next" | "shape" | "offset" | "history" | "chosen"
  >;
  /** The Sun's direction from an answer without an orbit. */
  sunDirection: PictureInputs["sunDirection"];
  /** The place in the form, and Flight Dynamics' last answer about one. */
  chosenPlace: Place | null;
  chosenAnswer: PictureAnswer | null;
  /** When `ops` says the newest Image was taken, by the Sim Clock. */
  cataloguedImageMs: number | null;
  stations: readonly StationInView[];
};

/** What the words show now, worked out a few times a second. */
type Words = {
  picture: SpacecraftPicture;
  /** The country below; undefined until the map has loaded. */
  below: string | null | undefined;
  /** Null without an imager, or before its model is known. */
  imager: ImagerView | null;
  held: boolean;
};

function halfSwathOf(shape: SpacecraftShape | null): number | null {
  return shape?.hasImager ? halfSwathShare(shape.model) : null;
}

/** Where the place in the form is, if Flight Dynamics has answered about it and not another. */
function chosenTargetAt({ chosenPlace, chosenAnswer }: Latest, simMs: number): ChosenTarget {
  if (!chosenPlace || chosenAnswer?.kind !== "picture") return { kind: "unknown" };
  const { moment, held } = momentAt(chosenAnswer.moments, simMs);
  if (held || !samePlace(chosenAnswer.place, chosenPlace)) return { kind: "unknown" };
  const { target } = moment.attitudes;
  return target ? { kind: "up", attitude: target } : { kind: "below" };
}

/** The later of two times, either of which may not be known. */
function latestOf(a: number | null, b: number | null): number | null {
  return a === null || b === null ? (a ?? b) : Math.max(a, b);
}

function daysOld(hours: number): string {
  return `${(hours / 24).toFixed(1)} days old`;
}

/** What is missing, in one line; null while everything answers. */
function problemLine(
  telemetry: PictureInputs["telemetry"],
  answer: PictureAnswer | null,
  positionPaused: boolean,
): string | null {
  if (telemetry.kind === "unreachable" || (telemetry.kind === "values" && telemetry.paused)) {
    return "Telemetry paused: Yamcs isn't responding. Retrying.";
  }
  if (positionPaused) return "Position paused: Flight Dynamics isn't responding. Retrying.";
  if (answer?.kind === "no_orbit_data") {
    const retry = answer.nextFetchAt.slice(11, 16);
    return `No orbit data yet. Thrax will retry CelesTrak at ${retry} UTC.`;
  }
  return telemetry.kind === "values" && telemetry.transmitterOff ? telemetry.headline : null;
}

/** "Over Estonia", with the element set's age when it is old enough to doubt. */
function overText(
  below: string | null,
  answer: Extract<PictureAnswer, { kind: "picture" }>,
): OverWords {
  const where = below ? `Over ${below}` : "Over open water";
  const stale = answer.staleness !== "nominal";
  return { text: stale ? `${where}, by elements ${daysOld(answer.ageHours)}` : where, stale };
}

/**
 * Follow the Active spacecraft's picture. The words change a few times a second; `frame` answers
 * for the instant it is asked, on a clock that runs on between the Sim Clock's readings.
 */
export function useSpacecraftPicture({
  passes,
  stations,
  contact,
  history,
  chosen,
  nowMs,
}: SpacecraftPictureInputs): SpacecraftPictureView {
  const addresses = useMissionAddresses();
  const current = useCurrentValues();
  const { speed, simNow } = useRunningClock();
  const offsetPoll = usePoll(newestHousekeepingUrl(addresses), OFFSET_POLL_MS, parseOnboardOffset);
  /** The clock's offset by the packets that came, once it differs from the archive's. */
  const [heardOffset, setHeardOffset] = useState<OnboardOffset | null>(null);
  const offset = heardOffset ?? offsetPoll.latest;

  const place = knownPlace(history, offset, nowMs);
  const picturePoll = usePoll(pictureUrl(addresses, speed, place), PICTURE_POLL_MS, parsePicture);
  const answer = picturePoll.latest;
  const chosenPlace =
    chosen?.name === "ADCS_TARGET" && chosen.valid ? placeIn(chosen.values) : null;
  const chosenPoll = usePoll(
    chosenPlace && pictureUrl(addresses, speed, chosenPlace),
    PICTURE_POLL_MS,
    parsePicture,
  );

  const stationNames = useMemo(
    () => new Map(stations.map((station) => [station.id, station.name])),
    [stations],
  );
  const telemetryInputs = {
    snapshot: current.snapshot,
    yamcsLost: current.lost,
    contact: contact.latest,
    contactLost: isLost(contact),
    passes: passes?.kind === "passes" ? passes.passes : [],
    stationNames,
    nowMs,
  };
  const telemetry = telemetryView(telemetryInputs);
  const heardBy = contact.latest && !isLost(contact) ? primeStationName(contact.latest) : null;
  const nextAos = nextAosText(telemetryInputs);
  const noneComing = passes?.kind === "passes" && !isLost(contact);

  // Only while a turn for an Image is expected does it matter whether one has been taken.
  const waitsForImage =
    current.snapshot !== null &&
    imageExpected({ history, snapshot: current.snapshot, offset, lastImageAtMs: null, nowMs });
  const imagesPoll = usePoll(
    waitsForImage ? imagesUrl(addresses) : null,
    IMAGES_POLL_MS,
    parseImages,
  );
  const newestImage = imagesPoll.latest?.reduce<number | null>(
    (newest, image) => latestOf(newest, Date.parse(image.captured_at)),
    null,
  );

  const latest = useRef<Latest>(null);
  // Written after each render, for the drawing loop, which runs on its own.
  useEffect(() => {
    latest.current = {
      inputs: {
        telemetry,
        station: heardBy?.toUpperCase() ?? null,
        next: nextAos ? `Next AOS ${nextAos}` : noneComing ? "No Pass in the next 24 hours" : null,
        shape: answer?.shape ?? null,
        offset,
        history,
        chosen,
      },
      sunDirection: answer?.kind === "no_orbit_data" ? answer.sunDirection : null,
      chosenPlace,
      chosenAnswer: chosenPoll.latest,
      cataloguedImageMs: newestImage ? utcFromOnboard(newestImage, offset) : null,
      stations: stations.map((station) => ({
        name: station.name,
        latitudeDeg: station.location.latitude_deg,
        longitudeDeg: station.location.longitude_deg,
        inContact: station.name === heardBy,
      })),
    };
  });
  const stretch = useRef<Stretch>(null);
  useEffect(() => {
    if (answer?.kind === "picture") stretch.current = joinStretches(stretch.current, answer);
    else if (answer) stretch.current = null;
  }, [answer]);

  const heardPacket = useRef<HeardPacket>(null);
  const progress = useRef<TurnProgress>(null);
  const images = useRef<ImagesSeen>({ files: null, lastImageAtMs: null });
  /** Everything the picture is decided from at this instant, or null before the first answers. */
  const inputsNow = useCallback((): PictureInputs | null => {
    const now = latest.current;
    const simMs = simNow();
    if (!now || simMs === null) return null;
    const at = stretch.current && momentAt(stretch.current.moments, simMs);
    const sampledMs = heardPacket.current
      ? sampledAt(heardPacket.current, now.inputs.offset, simMs)
      : simMs;
    return {
      ...now.inputs,
      moment: at?.moment ?? null,
      packetMoment: stretch.current && momentAt(stretch.current.moments, sampledMs).moment,
      positionHeld: at?.held ?? false,
      sunDirection: at?.moment.sunDirection ?? now.sunDirection,
      targetPlace: stretch.current?.place ?? null,
      chosenTarget: chosenTargetAt(now, simMs),
      progress: progress.current,
      lastImageAtMs: latestOf(images.current.lastImageAtMs, now.cataloguedImageMs),
      nowMs: simMs,
      sampledMs,
    };
  }, [simNow]);

  const loaded = useRef<typeof Scene>(null);
  const [words, setWords] = useState<Words | null>(null);
  useEffect(() => {
    const read = () => {
      const heard = latest.current?.inputs.telemetry;
      const simMs = simNow();
      if (heard?.kind === "values" && simMs !== null) {
        images.current = noticeImage(images.current, heard.snapshot, simMs);
        heardPacket.current = hearPacket(heardPacket.current, heard, simMs);
        const measured = offsetFrom(heardPacket.current, null);
        // Packets come a few tenths of a second unevenly, so only a real change counts.
        setHeardOffset((before) =>
          measured === null || Math.abs(measured.offsetS - (before?.offsetS ?? Infinity)) < 1
            ? before
            : measured,
        );
      }
      const inputs = inputsNow();
      if (!inputs) return;
      const turn = turnToGo(inputs);
      progress.current = turn && followTurn(progress.current, turn);
      const picture = decidePicture({ ...inputs, progress: progress.current });
      const { moment, shape, positionHeld: held } = inputs;
      const below =
        moment && loaded.current
          ? loaded.current.countryAt(
              loaded.current.EARTH.countries,
              moment.latitudeDeg,
              moment.longitudeDeg,
            )
          : undefined;
      const imager = shape?.hasImager ? imagerView(picture, moment, shape.model) : null;
      // Once the position stops, so does the ground under the imager.
      setWords((before) => ({
        picture,
        below,
        imager: held && before ? before.imager : imager,
        held,
      }));
    };
    read();
    const timer = setInterval(read, WORDS_EVERY_MS);
    return () => clearInterval(timer);
  }, [inputsNow, simNow]);
  const below = useRef<string | null>(null);
  useEffect(() => {
    below.current = words?.below ?? null;
  }, [words]);

  /** The last frame with a position to go by. */
  const moving = useRef<SceneFrame>(null);
  const frame = useCallback((): SceneFrame | null => {
    const inputs = inputsNow();
    if (!inputs) return null;
    const picture = decidePicture(inputs);
    const stations = latest.current?.stations ?? [];
    if (inputs.positionHeld && moving.current) {
      return { ...moving.current, stations, picture: stopPicture(moving.current.picture, picture) };
    }
    moving.current = {
      picture,
      moment: inputs.moment,
      sunDirection: inputs.sunDirection,
      stations,
      below: below.current,
      halfSwathShare: halfSwathOf(inputs.shape),
    };
    return moving.current;
  }, [inputsNow]);
  const mapLoaded = useCallback((module: typeof Scene) => {
    loaded.current = module;
  }, []);

  const positionPaused = isLost(picturePoll) && (answer === null || (words?.held ?? false));
  return {
    picture: words?.picture ?? null,
    over:
      answer?.kind === "picture" && words && words.below !== undefined
        ? overText(words.below, answer)
        : null,
    imager: words?.imager ?? null,
    problem: problemLine(telemetry, answer, positionPaused),
    shape: answer?.shape ?? null,
    frame,
    mapLoaded,
  };
}

/** The Sim Clock between its readings, for what moves on its own; null before the first one. */
function useRunningClock() {
  const clock = useSimClock();
  const reading = clock.status === "live" ? clock.reading : null;
  const speed = reading?.mode === "scenario" ? reading.speed_in_force : 1;
  const running = useRef<RunningClock>(null);
  const readMs = reading ? Date.parse(reading.utc) : null;
  useEffect(() => {
    if (readMs === null) return;
    running.current = readClock(running.current, { readMs, wallMs: performance.now(), speed });
  }, [readMs, speed]);
  const simNow = useCallback(
    () => running.current && clockAt(running.current, performance.now()),
    [],
  );
  return { speed, simNow };
}
