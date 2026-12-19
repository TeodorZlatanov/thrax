import type { Spacecraft } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { usePollEach } from "../polling/usePollEach";
import { activeRunUrl, parseActiveRun } from "./proceduresApi";

const RUNS_POLL_MS = 5_000;

const parseRun = (body: unknown) => ({ run: parseActiveRun(body) });

/** A Procedure run that hasn't ended, and the spacecraft it is worked on. */
export type SpacecraftRun = {
  spacecraft: Spacecraft;
  run: NonNullable<ReturnType<typeof parseActiveRun>>;
};

/** The Procedure runs going on `spacecraft`, at most one on each. */
export function useActiveRuns(spacecraft: readonly Spacecraft[]): SpacecraftRun[] {
  const runs = usePollEach(
    spacecraft.map((each) => ({
      key: String(each.noradId),
      url: activeRunUrl(spacecraftAddresses(each)),
    })),
    RUNS_POLL_MS,
    parseRun,
    { partial: true },
  );
  return spacecraft.flatMap((each) => {
    const run = runs.latest?.find((found) => found.key === String(each.noradId))?.answer.run;
    return run ? [{ spacecraft: each, run }] : [];
  });
}
