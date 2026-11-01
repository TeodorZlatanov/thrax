import { useCallback, useMemo, useState } from "react";

import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { IlluminationBadge } from "../eclipses/IlluminationBadge";
import { illuminationBadge } from "../eclipses/illumination";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import { PassPanel } from "../passes/PassPanel";
import { type PassesAnswer, parseLookAngles, parsePassDetail } from "../passes/passesApi";
import { usablePasses } from "../passes/passGreying";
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
import { LookAheadSlider } from "./LookAheadSlider";
import { MapLayersPanel } from "./MapLayersPanel";
import { OrbitCard } from "./OrbitCard";
import { OrbitDataBadge } from "./OrbitDataBadge";
import "./OrbitTracking.css";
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
};

/** Orbit Tracking: the globe with BALKAN-2-SIM on it, the pass panel, and the orbit readouts. */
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
}: OrbitTrackingProps) {
  const addresses = useMissionAddresses();
  const { flightDynamics } = addresses;
  const imagesPoll = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  const plansPoll = usePoll(plansUrl(addresses), IMAGES_POLL_MS, parsePlans, {
    refreshKey: addresses.mission,
  });
  // The Image last asked for from S15 stays the bright one until another is.
  const [chosenImage, setChosenImage] = useState<number | null>(imageToShow);
  if (imageToShow !== null && imageToShow !== chosenImage) setChosenImage(imageToShow);
  // The globe redraws every second with the spacecraft anyway, so these needn't be kept.
  const recent = recentFootprints(imagesPoll.latest ?? [], nowMs);
  const footprints = recent.map((each) => ({ ...each, chosen: each.number === chosenImage }));
  const requested = recent.find((each) => each.number === imageToShow) ?? null;
  const [lookAheadMinutes, setLookAheadMinutes] = useState(0);
  const lookAhead = `?offset_s=${lookAheadMinutes * 60}`;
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
  const greying = useMemo(() => ({ emulatorLost }), [emulatorLost]);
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

  const passList = passes.latest?.kind === "passes" ? passes.latest : null;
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
  const contactKey = lookAheadMinutes > 0 ? "" : inContact.map((pass) => pass.station_id).join(" ");
  const contacts = useMemo(() => (contactKey === "" ? [] : contactKey.split(" ")), [contactKey]);

  const [chosenPassId, setChosenPassId] = useState<string | null>(null);
  // A pass that leaves the list (its LOS, or a recompute that moves its AOS) closes its row.
  const selectedPassId =
    chosenPassId !== null && passList?.passes.some((pass) => pass.id === chosenPassId)
      ? chosenPassId
      : null;
  const passDetailPoll = usePoll(
    selectedPassId === null
      ? null
      : `${flightDynamics}/passes/${encodeURIComponent(selectedPassId)}`,
    PASS_DETAIL_POLL_MS,
    parsePassDetail,
  );
  const passDetail = passDetailPoll.latest;
  const selectedPass = useMemo(
    () =>
      passDetail && passDetail.id === selectedPassId
        ? {
            id: passDetail.id,
            stationId: passDetail.station_id,
            track: passDetail.ground_track.map((point): [number, number] => [
              point.longitude_deg,
              point.latitude_deg,
            ]),
          }
        : null,
    [passDetail, selectedPassId],
  );

  const changeLookAhead = useCallback((minutes: number) => setLookAheadMinutes(minutes), []);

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
        plannedCaptures={plannedCaptureMarks(plansPoll.latest, nowMs)}
        imageToShow={requested}
        onImageShown={onImageShown}
      />
      <span className="visually-hidden" role="status">
        {stale ? "Flight Dynamics isn't responding. Retrying." : ""}
      </span>
      <MapLayersPanel settings={layers} stationsStatus={stationsStatus} onChange={changeLayers} />
      <PassPanel
        answer={passes.latest}
        stale={isLost(passes)}
        nowMs={nowMs}
        stations={stations}
        greying={greying}
        lookAngles={lookAngles}
        lookAnglesStale={inContact.length > 0 && isLost(lookAnglesPoll)}
        selectedPassId={selectedPassId}
        onSelectPass={setChosenPassId}
      />
      <NotesButton screen="orbit-tracking" className="notes-button" />
      <div className="orbit-tracking-bottom">
        <div className="orbit-tracking-readouts">
          <div className="orbit-tracking-badges">
            <OrbitDataBadge current={elementSet} />
            <IlluminationBadge view={illuminationBadge(eclipses.latest, isLost(eclipses), nowMs)} />
          </div>
          {state && <OrbitCard state={state} stale={stale} />}
        </div>
        <LookAheadSlider minutes={lookAheadMinutes} onChange={changeLookAhead} />
      </div>
    </div>
  );
}
