import { useMemo, useState } from "react";

import { isLost, usePoll } from "../polling/usePoll";
import { parseElementSet, parseSpacecraftState } from "./flightDynamicsApi";
import { readFollowPreference, saveFollowPreference } from "./followPreference";
import { Globe } from "./Globe";
import { ALL_LAYERS_ON } from "./layers";
import { OrbitCard } from "./OrbitCard";
import { OrbitDataBadge } from "./OrbitDataBadge";
import "./OrbitTracking.css";
import { useStations } from "./useStations";

const STATE_POLL_MS = 1000;
const ELEMENT_SET_POLL_MS = 60_000;

/** Orbit Tracking: the globe with BALKAN-2-SIM on it, its orbit card and the orbit data badge. */
export function OrbitTracking() {
  const statePoll = usePoll("/api/fd/spacecraft-state", STATE_POLL_MS, parseSpacecraftState);
  const elementSetPoll = usePoll("/api/fd/element-set", ELEMENT_SET_POLL_MS, parseElementSet);
  const [follow, setFollow] = useState(readFollowPreference);
  const { stations } = useStations();

  const latest = statePoll.latest;
  const state = latest?.kind === "spacecraft_state" ? latest : null;
  const stale = isLost(statePoll);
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
        stations={stations}
        layers={ALL_LAYERS_ON}
        follow={follow}
        onFollowChange={changeFollow}
      />
      <span className="visually-hidden" role="status">
        {stale ? "Flight Dynamics isn't responding. Retrying." : ""}
      </span>
      <div className="orbit-tracking-bottom">
        <OrbitDataBadge current={elementSet} />
        {state && <OrbitCard state={state} stale={stale} />}
      </div>
    </div>
  );
}
