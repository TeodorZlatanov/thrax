import { useMemo, useState } from "react";

import type { MissionAddresses } from "./missionAddresses";

/** The choice that shows every spacecraft's rows. */
export const EVERY = "";

/** Which spacecraft's rows a screen of the whole fleet shows. */
export type SpacecraftFilterState = {
  missions: readonly MissionAddresses[];
  /** The chosen spacecraft's mission, or "" for every one. */
  chosen: string;
  choose: (mission: string) => void;
  shows: (mission: string) => boolean;
};

/** A filter over `missions`, on `initial` at first, showing them all when the chosen one is gone. */
export function useSpacecraftFilter(
  missions: readonly MissionAddresses[],
  initial: string | null = null,
): SpacecraftFilterState {
  const [wanted, choose] = useState(initial ?? EVERY);
  const chosen = missions.some((each) => each.mission === wanted) ? wanted : EVERY;
  return useMemo(
    () => ({
      missions,
      chosen,
      choose,
      shows: (mission: string) => chosen === EVERY || mission === chosen,
    }),
    [missions, chosen],
  );
}
