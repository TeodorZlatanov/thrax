import { useCallback, useMemo, useState } from "react";

import { PassPanel } from "../passes/PassPanel";
import type { PassesAnswer } from "../passes/passesApi";
import { stationNextPassLine } from "../passes/stationNextPass";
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
import { useStations } from "./useStations";

const STATE_POLL_MS = 1000;
const ELEMENT_SET_POLL_MS = 60_000;
const TRACK_POLL_MS = 60_000;

type OrbitTrackingProps = {
  passes: Poll<PassesAnswer>;
  /** The Sim Clock now, in ms since the epoch; browser time while its feed is lost. */
  nowMs: number;
};

/** Orbit Tracking: the globe with BALKAN-2-SIM on it, the pass panel, and the orbit readouts. */
export function OrbitTracking({ passes, nowMs }: OrbitTrackingProps) {
  const [lookAheadMinutes, setLookAheadMinutes] = useState(0);
  const lookAhead = `?offset_s=${lookAheadMinutes * 60}`;
  const statePoll = usePoll(
    `/api/fd/spacecraft-state${lookAhead}`,
    STATE_POLL_MS,
    parseSpacecraftState,
  );
  const elementSetPoll = usePoll("/api/fd/element-set", ELEMENT_SET_POLL_MS, parseElementSet);
  const [follow, setFollow] = useState(readFollowPreference);
  const { stations, status: stationsStatus } = useStations();
  const [layers, setLayers] = useState(readLayerSettings);
  const drawnLayers = useMemo(() => layersToDraw(layers), [layers]);

  const latest = statePoll.latest;
  const state = latest?.kind === "spacecraft_state" ? latest : null;
  const stale = isLost(statePoll);
  // A new element set changes the whole track, so it is fetched again at once.
  const trackPoll = usePoll(
    `/api/fd/track${lookAhead}`,
    TRACK_POLL_MS,
    parseTrack,
    state?.element_set_epoch,
  );
  const trackAnswer = trackPoll.latest?.kind === "track" ? trackPoll.latest : null;
  const { track, ring } = useMemo(() => {
    if (!state || !trackAnswer) return { track: null, ring: null };
    // The marker's own time: the Sim Clock, plus the look-ahead while previewing.
    const utcMs = Date.parse(state.sim_clock_utc) + state.offset_s * 1000;
    const marker = { utcMs, longitudeDeg: state.longitude_deg, latitudeDeg: state.latitude_deg };
    return {
      track: splitTrack(trackAnswer.ground_track, marker),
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
        follow={follow}
        onFollowChange={changeFollow}
        stationNextPass={(stationId) => stationNextPassLine(passes.latest, stationId, nowMs)}
      />
      <span className="visually-hidden" role="status">
        {stale ? "Flight Dynamics isn't responding. Retrying." : ""}
      </span>
      <MapLayersPanel settings={layers} stationsStatus={stationsStatus} onChange={changeLayers} />
      <PassPanel answer={passes.latest} stale={isLost(passes)} nowMs={nowMs} stations={stations} />
      <div className="orbit-tracking-bottom">
        <div className="orbit-tracking-readouts">
          <OrbitDataBadge current={elementSet} />
          {state && <OrbitCard state={state} stale={stale} />}
        </div>
        <LookAheadSlider minutes={lookAheadMinutes} onChange={changeLookAhead} />
      </div>
    </div>
  );
}
