import { Fragment, type ReactNode, useCallback, useState } from "react";

import { ACTIVE_RUN_URL, parseRunOrNone } from "../instructor/instructorApi";
import { usePoll } from "../polling/usePoll";
import { LIVE_ADDRESSES, scenarioAddresses } from "./missionAddresses";
import { MissionAddressesProvider } from "./MissionAddressesProvider";
import { EndedRunContext } from "./useRunEnding";
import { ScenarioRunContext } from "./useScenarioRun";

const ACTIVE_RUN_POLL_MS = 2_000;

/**
 * Every screen follows the mission: the Scenario run while one is active, the Live Mission
 * otherwise. A switch remounts everything below, so no screen keeps an answer from the other
 * mission while its first answer from this one is on its way. Until `ops` first answers, and
 * while it doesn't, the screens stay on the mission they show. When a run ends, the Live Mission's
 * screens are told once which run it was, to open its debrief.
 */
export function MissionFollower({ children }: { children: ReactNode }) {
  const active = usePoll(ACTIVE_RUN_URL, ACTIVE_RUN_POLL_MS, parseRunOrNone);
  const run = active.latest?.run ?? null;
  const addresses = run ? scenarioAddresses(run.id) : LIVE_ADDRESSES;
  // The run whose end this browser saw, until the Live Mission's screens have opened its debrief.
  const [shownRun, setShownRun] = useState<number | null>(null);
  const [endedRun, setEndedRun] = useState<number | null>(null);
  const runId = run?.id ?? null;
  if (runId !== shownRun) {
    setShownRun(runId);
    if (shownRun !== null && runId === null) setEndedRun(shownRun);
  }
  const seen = useCallback(() => setEndedRun(null), []);
  return (
    <MissionAddressesProvider addresses={addresses}>
      <ScenarioRunContext.Provider value={run}>
        <EndedRunContext.Provider value={{ runId: endedRun, seen }}>
          <Fragment key={addresses.mission}>{children}</Fragment>
        </EndedRunContext.Provider>
      </ScenarioRunContext.Provider>
    </MissionAddressesProvider>
  );
}
