import { useMemo, useState } from "react";

import { SPACECRAFT_COLOURS } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useScenarioRun } from "../mission/useScenarioRun";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost } from "../polling/usePoll";
import { usePollEach } from "../polling/usePollEach";
import { parseSpacecraftState, parseTrack } from "./flightDynamicsApi";
import type { GlobeOtherSpacecraft } from "./globe/drawGlobe";
import { ringAt, splitTrack } from "./globe/track";

const STATE_POLL_MS = 1000;
const TRACK_POLL_MS = 60_000;

/** The rest of the fleet on the globe, and which of them the pointer is on. */
export type OtherSpacecraft = {
  others: GlobeOtherSpacecraft[];
  pointAt: (noradId: number | null) => void;
};

/**
 * Where every flying spacecraft but the Active one is, `lookAhead` after now, such as
 * "?offset_s=600". A Scenario run has the sky to itself: its clock isn't the fleet's.
 */
export function useOtherSpacecraft(lookAhead: string): OtherSpacecraft {
  const fleet = useFleet();
  const active = useMissionAddresses().spacecraft.noradId;
  const inScenario = useScenarioRun() !== null;
  const flying = useMemo(
    () => (inScenario ? [] : flyingOf(fleet).filter((each) => each.noradId !== active)),
    [fleet, active, inScenario],
  );
  const asks = (path: string) =>
    flying.map((each) => ({
      key: String(each.noradId),
      url: `${spacecraftAddresses(each).flightDynamics}/${path}${lookAhead}`,
    }));
  const states = usePollEach(asks("spacecraft-state"), STATE_POLL_MS, parseSpacecraftState, {
    partial: true,
  });
  const tracks = usePollEach(asks("track"), TRACK_POLL_MS, parseTrack, { partial: true });
  const [pointedAt, pointAt] = useState<number | null>(null);
  const stale = isLost(states);

  const others = useMemo(
    () =>
      flying.flatMap((spacecraft): GlobeOtherSpacecraft[] => {
        const key = String(spacecraft.noradId);
        const found = states.latest?.find((each) => each.key === key);
        const state = found?.answer;
        if (state?.kind !== "spacecraft_state") return [];
        const answer = tracks.latest?.find((each) => each.key === key)?.answer;
        const track = answer?.kind === "track" ? answer : null;
        const utcMs = Date.parse(state.sim_clock_utc) + state.offset_s * 1000;
        const marker = {
          utcMs,
          longitudeDeg: state.longitude_deg,
          latitudeDeg: state.latitude_deg,
        };
        return [
          {
            noradId: spacecraft.noradId,
            spacecraft: {
              name: spacecraft.name,
              colour: SPACECRAFT_COLOURS[spacecraft.colour],
              longitudeDeg: state.longitude_deg,
              latitudeDeg: state.latitude_deg,
              altitudeKm: state.altitude_km,
              footprintRadiusDeg: state.footprint_radius_deg,
              stale: stale || found?.lost === true,
            },
            ring: track && ringAt(track, utcMs),
            // Split again every second, so only for the one whose ground track is drawn.
            track:
              track && spacecraft.noradId === pointedAt
                ? splitTrack(track.ground_track, marker, track.eclipses)
                : null,
            pointedAt: spacecraft.noradId === pointedAt,
          },
        ];
      }),
    [flying, states.latest, tracks.latest, pointedAt, stale],
  );
  return { others, pointAt };
}
