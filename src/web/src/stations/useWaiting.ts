import { NEXT_PASS_QUEUE } from "../commanding/commandingApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { flyingOf, useFleet } from "../mission/useFleet";
import { fileDownlinksUrl, parseFileDownlinks } from "../payload/payloadApi";
import { parsePasses } from "../passes/passesApi";
import { usablePasses } from "../passes/passGreying";
import { passesInProgress, nextPass } from "../passes/passTimes";
import { usePollEach } from "../polling/usePollEach";
import { useYamcsRecords } from "../yamcsFeed/useYamcsRecord";
import type { Waiting } from "./conflictsView";

const FILE_DOWNLINKS_POLL_MS = 15_000;

/** What waits on each flying spacecraft, by catalogue number, while `wanted`. */
export function useWaiting(wanted: boolean, nowMs: number): (noradId: number) => Waiting {
  const fleet = useFleet();
  const missions = flyingOf(fleet).map(spacecraftAddresses);
  const queues = useYamcsRecords(NEXT_PASS_QUEUE, missions);
  const downlinks = usePollEach(
    wanted ? missions.map((each) => ({ key: each.mission, url: fileDownlinksUrl(each) })) : null,
    FILE_DOWNLINKS_POLL_MS,
    parseFileDownlinks,
  );
  const passes = usePollEach(
    wanted
      ? missions.map((each) => ({ key: each.mission, url: `${each.flightDynamics}/passes` }))
      : null,
    FILE_DOWNLINKS_POLL_MS,
    parsePasses,
    { partial: true },
  );
  return (noradId) => {
    const mission = missions.find((each) => each.spacecraft.noradId === noradId)?.mission;
    if (mission === undefined) {
      return { commands: null, fileDownlinks: null, nextPassId: null };
    }
    const queue = queues.get(mission);
    const files = downlinks.latest?.find((each) => each.key === mission)?.answer;
    const predicted = passes.latest?.find((each) => each.key === mission)?.answer;
    const usable =
      predicted?.kind === "passes" ? usablePasses(predicted.passes, { emulatorLost: false }) : [];
    return {
      nextPassId: (passesInProgress(usable, nowMs)[0] ?? nextPass(usable, nowMs))?.id ?? null,
      commands: queue === undefined || queue.lost ? null : (queue.latest?.length ?? null),
      fileDownlinks: files?.filter((each) => each.state !== "completed").length ?? null,
    };
  };
}
