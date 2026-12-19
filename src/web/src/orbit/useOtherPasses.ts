import { useMemo } from "react";

import type { Spacecraft } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { useScenarioRun } from "../mission/useScenarioRun";
import { type PassesAnswer, type PassSummary, parsePasses } from "../passes/passesApi";
import { usePollEach } from "../polling/usePollEach";

const PASSES_POLL_MS = 15_000;

/** Another flying spacecraft's Passes in the next 24 hours. */
export type OtherPasses = {
  spacecraft: Spacecraft;
  passes: PassSummary[];
  /** What its Flight Dynamics said; undefined until it has answered. */
  answer: PassesAnswer | undefined;
};

/** The Passes of every flying spacecraft but the Active one; none during a Scenario run. */
export function useOtherPasses(): OtherPasses[] {
  const fleet = useFleet();
  const active = useMissionAddresses().spacecraft.noradId;
  const inScenario = useScenarioRun() !== null;
  const flying = useMemo(
    () => (inScenario ? [] : flyingOf(fleet).filter((each) => each.noradId !== active)),
    [fleet, active, inScenario],
  );
  const polls = usePollEach(
    flying.map((each) => ({
      key: String(each.noradId),
      url: `${spacecraftAddresses(each).flightDynamics}/passes`,
    })),
    PASSES_POLL_MS,
    parsePasses,
    { partial: true },
  );
  return useMemo(
    () =>
      flying.map((spacecraft) => {
        const answer = polls.latest?.find(
          (each) => each.key === String(spacecraft.noradId),
        )?.answer;
        return { spacecraft, passes: answer?.kind === "passes" ? answer.passes : [], answer };
      }),
    [flying, polls.latest],
  );
}
