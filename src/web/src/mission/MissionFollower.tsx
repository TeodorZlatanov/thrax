import { Fragment, type ReactNode, useCallback, useMemo, useState } from "react";

import { ACTIVE_RUN_URL, parseRunOrNone } from "../instructor/instructorApi";
import { isLost, usePoll } from "../polling/usePoll";
import { activeOf, readActiveSpacecraft, saveActiveSpacecraft } from "./activeSpacecraft";
import { BALKAN_2, FLEET_URL, parseFleet, type Spacecraft } from "./fleetApi";
import { scenarioAddresses, spacecraftAddresses } from "./missionAddresses";
import { MissionAddressesProvider } from "./MissionAddressesProvider";
import { type Arrival, FleetContext } from "./useFleet";
import { EndedRunContext } from "./useRunEnding";
import { ScenarioRunContext } from "./useScenarioRun";
import "./FleetUnknown.css";

const ACTIVE_RUN_POLL_MS = 2_000;
const FLEET_POLL_MS = 5_000;
const ONLY_BALKAN_2: Spacecraft[] = [BALKAN_2];

/** The fleet, the same object until something in it changes, so no screen redraws for nothing. */
function useFleetPoll(refreshes: number): {
  spacecraft: Spacecraft[];
  lost: boolean;
  known: boolean;
} {
  const poll = usePoll(FLEET_URL, FLEET_POLL_MS, parseFleet, { refreshKey: String(refreshes) });
  const text = poll.latest === null ? null : JSON.stringify(poll.latest);
  const spacecraft = useMemo(
    () => (text === null ? ONLY_BALKAN_2 : (JSON.parse(text) as Spacecraft[])),
    [text],
  );
  return { spacecraft, lost: isLost(poll), known: text !== null };
}

/** A window on another spacecraft that can't learn the fleet: it waits, or opens on BALKAN-2-SIM. */
function FleetUnknown({ onOpen }: { onOpen: () => void }) {
  return (
    <div className="fleet-unknown" role="status">
      <p>Flight Dynamics isn&apos;t responding, so the fleet isn&apos;t known. Retrying.</p>
      <button type="button" className="button" onClick={onOpen}>
        Work with BALKAN-2-SIM
      </button>
    </div>
  );
}

/**
 * Every screen follows the mission: the Scenario run while one is active, the Active spacecraft's
 * Live Mission otherwise. A switch remounts everything below, so no screen keeps an answer, or a
 * half-filled Command form, from the other mission. Until `ops` first answers, and while it
 * doesn't, the screens stay on the mission they show. When a run ends, the Live Mission's screens
 * are told once which run it was, to open its debrief.
 */
export function MissionFollower({ children }: { children: ReactNode }) {
  const active = usePoll(ACTIVE_RUN_URL, ACTIVE_RUN_POLL_MS, parseRunOrNone);
  const run = active.latest?.run ?? null;
  const [refreshes, setRefreshes] = useState(0);
  const { spacecraft, lost, known } = useFleetPoll(refreshes);
  const [chosen, setChosen] = useState(readActiveSpacecraft);
  const activeSpacecraft = activeOf(spacecraft, chosen);
  const runId = run?.id ?? null;
  const addresses = useMemo(
    () => (runId === null ? spacecraftAddresses(activeSpacecraft) : scenarioAddresses(runId)),
    [runId, activeSpacecraft],
  );
  const [arrival, setArrival] = useState<Arrival | null>(null);
  const activate = useCallback(
    (noradId: number, opensOn: Arrival = {}) => {
      // A retired spacecraft has no screens, and falling back to BALKAN-2-SIM would show its data.
      if (!spacecraft.some((each) => each.noradId === noradId && each.retiredAt === null)) return;
      saveActiveSpacecraft(noradId);
      setArrival(opensOn);
      setChosen(noradId);
    },
    [spacecraft],
  );
  const arrived = useCallback(() => setArrival(null), []);
  const refresh = useCallback(() => setRefreshes((count) => count + 1), []);
  const fleet = useMemo(
    () => ({ spacecraft, lost, activate, arrival, arrived, refresh }),
    [spacecraft, lost, activate, arrival, arrived, refresh],
  );
  // The run whose end this browser saw, until the Live Mission's screens have opened its debrief.
  const [shownRun, setShownRun] = useState<number | null>(null);
  const [endedRun, setEndedRun] = useState<number | null>(null);
  if (runId !== shownRun) {
    setShownRun(runId);
    if (shownRun !== null && runId === null) setEndedRun(shownRun);
  }
  const seen = useCallback(() => setEndedRun(null), []);
  // A window that was on another spacecraft waits for the fleet, rather than open on
  // BALKAN-2-SIM and change a moment later.
  if (!known && runId === null && chosen !== BALKAN_2.noradId) {
    return lost ? <FleetUnknown onOpen={() => setChosen(BALKAN_2.noradId)} /> : null;
  }
  return (
    <FleetContext value={fleet}>
      <MissionAddressesProvider addresses={addresses}>
        <ScenarioRunContext.Provider value={run}>
          <EndedRunContext.Provider value={{ runId: endedRun, seen }}>
            <Fragment key={addresses.mission}>{children}</Fragment>
          </EndedRunContext.Provider>
        </ScenarioRunContext.Provider>
      </MissionAddressesProvider>
    </FleetContext>
  );
}
