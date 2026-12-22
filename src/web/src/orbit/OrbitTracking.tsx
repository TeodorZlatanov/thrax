import { useCallback, useMemo, useState } from "react";

import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { IlluminationBadge } from "../eclipses/IlluminationBadge";
import { illuminationBadge } from "../eclipses/illumination";
import { SPACECRAFT_COLOURS } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { StationConflict } from "../stations/conflictsApi";
import { NotesButton } from "../notes/NotesButton";
import { type ChosenPass, PassPanel } from "../passes/PassPanel";
import { type PassesAnswer, parseLookAngles, parsePassDetail } from "../passes/passesApi";
import { type GreyingContext, usablePasses } from "../passes/passGreying";
import {
  stationStatus,
  stationStatusLine,
  type StationStatusKind,
} from "../stations/stationStatus";
import type { Contact } from "../telemetry/contactApi";
import { passesInProgress } from "../passes/passTimes";
import { stationNextPassLine } from "../passes/stationNextPass";
import { recentFootprints } from "../payload/footprint";
import { imagesUrl, parseImages } from "../payload/payloadApi";
import { plannedCaptureMarks } from "../payload/planView";
import { parsePlans, plansUrl } from "../payload/plansApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { parseElementSet, parseSpacecraftState, parseTrack } from "./flightDynamicsApi";
import { readFollowPreference, saveFollowPreference } from "./followPreference";
import { Globe } from "./Globe";
import { ringAt, splitTrack } from "./globe/track";
import { type LayerSettings, layersToDraw, readLayerSettings, saveLayerSettings } from "./layers";
import { lookAheadTo } from "./lookAhead";
import { MapLayersPanel } from "./MapLayersPanel";
import { OrbitCard } from "./OrbitCard";
import { OrbitDataBadge } from "./OrbitDataBadge";
import { PreviewNotice } from "./PreviewNotice";
import "./OrbitTracking.css";
import { useOtherPasses } from "./useOtherPasses";
import { useOtherSpacecraft } from "./useOtherSpacecraft";
import type { StationsLoad } from "./useStations";

const STATE_POLL_MS = 1000;
const ELEMENT_SET_POLL_MS = 60_000;
const TRACK_POLL_MS = 60_000;
const LOOK_ANGLES_POLL_MS = 1000;
// A pass's track only changes with a new element set, which arrives every few hours.
const PASS_DETAIL_POLL_MS = 60_000;
const IMAGES_POLL_MS = 30_000;

type OrbitTrackingProps = {
  passes: Poll<PassesAnswer>;
  eclipses: Poll<EclipsesAnswer>;
  /** The Ground Station Emulator's `/contact` poll, for each Station status. */
  contact: Poll<Contact>;
  /** The Sim Clock now, in ms since the epoch; browser time while its feed is lost. */
  nowMs: number;
  stationsLoad: StationsLoad;
  /** A station to face with its card open, asked for from the Ground Stations screen. */
  stationToShow: string | null;
  onStationShown: () => void;
  onOpenGroundStations: (stationId: string) => void;
  /** An Image to face, by number, asked for from S15; `onImageShown` says it has been. */
  imageToShow: number | null;
  onImageShown: () => void;
  greying: GreyingContext;
  /** The Station conflicts of the next 24 hours, marked on the Passes they are between. */
  conflicts: readonly StationConflict[];
  onOpenConflict: (conflictId: string) => void;
};

/** Orbit Tracking: the globe with the fleet on it, the pass panel, and the orbit readouts. */
export function OrbitTracking({
  passes,
  eclipses,
  contact,
  nowMs,
  stationsLoad,
  stationToShow,
  onStationShown,
  onOpenGroundStations,
  imageToShow,
  onImageShown,
  greying,
  conflicts,
  onOpenConflict,
}: OrbitTrackingProps) {
  const addresses = useMissionAddresses();
  const { flightDynamics, spacecraft: active } = addresses;
  const { spacecraft: fleet, activate } = useFleet();
  const imagesPoll = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  const plansPoll = usePoll(plansUrl(addresses), IMAGES_POLL_MS, parsePlans, {
    refreshKey: addresses.mission,
  });
  // The Image last asked for from S15 stays the bright one until another is.
  const [chosenImage, setChosenImage] = useState<number | null>(imageToShow);
  if (imageToShow !== null && imageToShow !== chosenImage) setChosenImage(imageToShow);
  // By the minute, so the globe isn't redrawn for them each time the clock or a poll ticks.
  const minuteMs = Math.floor(nowMs / 60_000) * 60_000;
  const recent = useMemo(
    () => recentFootprints(imagesPoll.latest ?? [], minuteMs, active.model),
    [imagesPoll.latest, minuteMs, active.model],
  );
  const footprints = useMemo(
    () => recent.map((each) => ({ ...each, chosen: each.number === chosenImage })),
    [recent, chosenImage],
  );
  const requested = recent.find((each) => each.number === imageToShow) ?? null;
  const otherPasses = useOtherPasses();
  const passList = passes.latest?.kind === "passes" ? passes.latest : null;
  const [chosenPass, setChosenPass] = useState<ChosenPass | null>(null);
  // A pass that leaves the list (its LOS, or a recompute that moves its AOS) closes its row.
  const listed = [
    { noradId: active.noradId, passes: passList?.passes ?? [] },
    ...otherPasses.map((each) => ({ noradId: each.spacecraft.noradId, passes: each.passes })),
  ];
  const selected =
    chosenPass !== null &&
    listed.some(
      (each) =>
        each.noradId === chosenPass.noradId &&
        each.passes.some((pass) => pass.id === chosenPass.id),
    )
      ? chosenPass
      : null;
  // How far past now the globe shows; it runs on from there. The opened pass owns the preview, so
  // it ends when that row closes.
  const [previewS, setPreviewS] = useState(0);
  if (selected === null && previewS > 0) setPreviewS(0);
  const [previewsAsked, setPreviewsAsked] = useState(0);
  const lookAhead = `?offset_s=${previewS}`;
  const { others, pointAt } = useOtherSpacecraft(lookAhead);
  const statePoll = usePoll(
    `${flightDynamics}/spacecraft-state${lookAhead}`,
    STATE_POLL_MS,
    parseSpacecraftState,
  );
  const elementSetPoll = usePoll(
    `${flightDynamics}/element-set`,
    ELEMENT_SET_POLL_MS,
    parseElementSet,
  );
  const [follow, setFollow] = useState(readFollowPreference);
  const { stations, status: stationsStatus } = stationsLoad;
  const [layers, setLayers] = useState(readLayerSettings);
  const drawnLayers = useMemo(() => layersToDraw(layers), [layers]);

  const latest = statePoll.latest;
  const state = latest?.kind === "spacecraft_state" ? latest : null;
  const stale = isLost(statePoll);
  // A new element set changes the whole track, so it is fetched again at once.
  const trackPoll = usePoll(`${flightDynamics}/track${lookAhead}`, TRACK_POLL_MS, parseTrack, {
    refreshKey: state?.element_set_epoch,
  });
  const trackAnswer = trackPoll.latest?.kind === "track" ? trackPoll.latest : null;
  const { track, ring } = useMemo(() => {
    if (!state || !trackAnswer) return { track: null, ring: null };
    // The marker's own time: the Sim Clock, plus the look-ahead while previewing.
    const utcMs = Date.parse(state.sim_clock_utc) + state.offset_s * 1000;
    const marker = { utcMs, longitudeDeg: state.longitude_deg, latitudeDeg: state.latitude_deg };
    return {
      track: splitTrack(trackAnswer.ground_track, marker, trackAnswer.eclipses),
      ring: ringAt(trackAnswer, utcMs),
    };
  }, [state, trackAnswer]);
  const sunLatitude = latest?.subsolar_latitude_deg;
  const sunLongitude = latest?.subsolar_longitude_deg;
  // One object per Sun position, so the globe redraws only when the Sun has moved.
  const sun = useMemo(
    () =>
      sunLatitude === undefined || sunLongitude === undefined
        ? null
        : { latitudeDeg: sunLatitude, longitudeDeg: sunLongitude },
    [sunLatitude, sunLongitude],
  );
  // A "no orbit data" answer from the state endpoint is newer than the minute-old badge poll.
  const elementSet = latest?.kind === "no_orbit_data" ? latest : elementSetPoll.latest;

  const emulatorLost = isLost(contact);
  const statusOf = (stationId: string) => stationStatus(stationId, contact.latest, emulatorLost);
  // Keyed by text, so the globe redraws when a status changes, not on every `/contact` answer.
  const statusKey = stations
    .map((station) => `${station.id}=${statusOf(station.id).kind}`)
    .join(" ");
  const stationStatuses = useMemo(
    () =>
      new Map(
        statusKey
          .split(" ")
          .filter((entry) => entry !== "")
          .map((entry) => entry.split("=") as [string, StationStatusKind]),
      ),
    [statusKey],
  );

  // A greyed pass is no contact: no look angles are asked for and no contact line is drawn.
  const inContact = passList ? passesInProgress(usablePasses(passList.passes, greying), nowMs) : [];
  // The look angles only matter during a pass, so they are only asked for then.
  const lookAnglesPoll = usePoll(
    inContact.length > 0 ? `${flightDynamics}/look-angles` : null,
    LOOK_ANGLES_POLL_MS,
    parseLookAngles,
  );
  const lookAngles = lookAnglesPoll.latest?.kind === "look_angles" ? lookAnglesPoll.latest : null;
  // The contact line joins a station to the live position, so it isn't drawn while previewing.
  const contactKey = previewS > 0 ? "" : inContact.map((pass) => pass.station_id).join(" ");
  const contacts = useMemo(() => (contactKey === "" ? [] : contactKey.split(" ")), [contactKey]);

  const selectedPassId = selected?.id ?? null;
  const flownBy = fleet.find((each) => each.noradId === selected?.noradId);
  const passDetailPoll = usePoll(
    selected === null
      ? null
      : `${
          selected.noradId === active.noradId || flownBy === undefined
            ? flightDynamics
            : spacecraftAddresses(flownBy).flightDynamics
        }/passes/${encodeURIComponent(selected.id)}`,
    PASS_DETAIL_POLL_MS,
    parsePassDetail,
  );
  const passDetail = passDetailPoll.latest;
  const selectedColour = flownBy ? SPACECRAFT_COLOURS[flownBy.colour] : undefined;
  const selectedPass = useMemo(
    () =>
      passDetail && passDetail.id === selectedPassId
        ? {
            // The globe turns to a pass with a new id, so each preview asked for turns it back.
            id: `${passDetail.id}#${previewsAsked}`,
            stationId: passDetail.station_id,
            colour: selectedColour,
            track: passDetail.ground_track.map((point): [number, number] => [
              point.longitude_deg,
              point.latitude_deg,
            ]),
          }
        : null,
    [passDetail, selectedPassId, selectedColour, previewsAsked],
  );

  const plannedCaptures = useMemo(
    () => plannedCaptureMarks(plansPoll.latest, minuteMs),
    [plansPoll.latest, minuteMs],
  );

  const selectPass = useCallback((pass: ChosenPass | null) => {
    setChosenPass(pass);
    setPreviewS(0);
  }, []);
  const backToLive = useCallback(() => setPreviewS(0), []);
  const previewMoment = (utc: string) => {
    const seconds = lookAheadTo(utc, nowMs);
    if (seconds === null) return;
    setPreviewS(seconds);
    setPreviewsAsked((asked) => asked + 1);
  };

  const changeLayers = (next: LayerSettings) => {
    setLayers(next);
    saveLayerSettings(next);
  };

  const changeFollow = (next: boolean) => {
    setFollow(next);
    saveFollowPreference(next);
  };

  return (
    <div className="orbit-tracking">
      <Globe
        active={active}
        others={others}
        onPointAt={pointAt}
        onActivate={activate}
        state={state}
        stale={stale}
        sun={sun}
        track={track}
        ring={ring}
        stations={stations}
        layers={drawnLayers}
        contacts={contacts}
        selectedPass={selectedPass}
        follow={follow}
        onFollowChange={changeFollow}
        stationStatuses={stationStatuses}
        stationStatusLine={(stationId) => stationStatusLine(statusOf(stationId), nowMs)}
        stationNextPass={(stationId) =>
          stationNextPassLine(passes.latest, stationId, nowMs, greying)
        }
        stationToShow={stationToShow}
        onStationShown={onStationShown}
        onOpenGroundStations={onOpenGroundStations}
        footprints={footprints}
        plannedCaptures={plannedCaptures}
        imageToShow={requested}
        onImageShown={onImageShown}
      />
      <span className="visually-hidden" role="status">
        {stale
          ? "Flight Dynamics isn't responding. Retrying."
          : previewS > 0
            ? "Previewing the pass's highest point"
            : ""}
      </span>
      <div className="globe-view-controls">
        <MapLayersPanel settings={layers} stationsStatus={stationsStatus} onChange={changeLayers} />
        {previewS > 0 && (
          <PreviewNotice
            shownMs={nowMs + previewS * 1000}
            nowMs={nowMs}
            onBackToLive={backToLive}
          />
        )}
      </div>
      <PassPanel
        answer={passes.latest}
        stale={isLost(passes)}
        nowMs={nowMs}
        stations={stations}
        greying={greying}
        lookAngles={lookAngles}
        lookAnglesStale={inContact.length > 0 && isLost(lookAnglesPoll)}
        selectedPass={selected}
        onSelectPass={selectPass}
        previewing={previewS > 0}
        onPreview={previewMoment}
        onBackToLive={backToLive}
        spacecraft={active}
        others={otherPasses}
        conflicts={conflicts}
        onOpenConflict={onOpenConflict}
      />
      <NotesButton screen="orbit-tracking" className="notes-button" />
      <div className="surface orbit-readout">
        {state && <OrbitCard state={state} stale={stale} />}
        <IlluminationBadge view={illuminationBadge(eclipses.latest, isLost(eclipses), nowMs)} />
        <OrbitDataBadge current={elementSet} />
      </div>
    </div>
  );
}
