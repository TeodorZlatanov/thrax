import { createContext, useContext } from "react";

import type { ScenarioRun } from "../instructor/instructorApi";

/** The Scenario run on screen, or null on the Live Mission. */
export const ScenarioRunContext = createContext<ScenarioRun | null>(null);

/** The Scenario run on screen, or null on the Live Mission. */
export function useScenarioRun(): ScenarioRun | null {
  return useContext(ScenarioRunContext);
}
