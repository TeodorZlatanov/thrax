import { useMemo } from "react";

import type { SpacecraftIdentity } from "../mission/fleetApi";
import type { MissionAddresses } from "../mission/missionAddresses";
import { useShiftMissions } from "../mission/useFleet";
import { useYamcsRecords } from "../yamcsFeed/useYamcsRecord";
import { type Alarm, DUMP_ALARMS, REALTIME_ALARMS } from "./alarmsApi";

/** An active alarm, and the mission whose Yamcs raised it, where it is acknowledged. */
export type MissionAlarm = Alarm & { mission: string };

/** Yamcs's active alarms, for every screen. One spacecraft's silence never hides another's. */
export type ActiveAlarms = {
  /** The alarms known so far; null until any mission's Yamcs has answered. */
  alarms: MissionAlarm[] | null;
  /** No mission's Yamcs can be heard. */
  lost: boolean;
  /** The missions whose alarms were never read, such as a spacecraft's just added. */
  unread: ReadonlySet<string>;
  /** The missions whose Yamcs can't be heard, so what is known of them may be out of date. */
  unheard: ReadonlySet<string>;
  /** The missions they are from: every flying spacecraft's, or the Scenario run's. */
  missions: readonly MissionAddresses[];
};

/**
 * Hear every mission's alarm servers, live and dumped Telemetry, for the count, the notice and
 * S9. A shift watches the whole fleet, whichever spacecraft is active.
 */
export function useAlarms(): ActiveAlarms {
  const missions = useShiftMissions();
  const realtime = useYamcsRecords(REALTIME_ALARMS, missions);
  const dump = useYamcsRecords(DUMP_ALARMS, missions);
  return useMemo(() => {
    const records = missions.flatMap(({ mission }) =>
      [realtime, dump].map((each) => ({ mission, known: each.get(mission) })),
    );
    const missionsWhere = (holds: (record: (typeof records)[number]) => boolean) =>
      new Set(records.filter(holds).map(({ mission }) => mission));
    const unread = missionsWhere(({ known }) => (known?.latest ?? null) === null);
    const unheard = missionsWhere(({ known }) => known?.lost === true);
    return {
      alarms:
        unread.size === missions.length
          ? null
          : records.flatMap(({ mission, known }) =>
              (known?.latest ?? []).map((alarm) => ({ ...alarm, mission })),
            ),
      lost: unheard.size === missions.length,
      unread,
      unheard,
      missions,
    };
  }, [missions, realtime, dump]);
}

/** One mission's own active alarms; null while they aren't known, which isn't the same as none. */
export function alarmsOf(
  active: Pick<ActiveAlarms, "alarms" | "unread" | "unheard" | "missions">,
  mission: string,
): MissionAlarm[] | null {
  const known =
    active.missions.some((each) => each.mission === mission) &&
    !active.unread.has(mission) &&
    !active.unheard.has(mission);
  return known ? (active.alarms?.filter((alarm) => alarm.mission === mission) ?? null) : null;
}

/** The names of the spacecraft that can't be heard while others can, or null. */
export function unheardNames(active: ActiveAlarms): string | null {
  if (active.lost || active.unheard.size === 0) return null;
  return active.missions
    .filter((each) => active.unheard.has(each.mission))
    .map((each) => each.spacecraft.name)
    .join(", ");
}

/** The spacecraft an alarm is from. */
export function spacecraftOfAlarm(
  missions: readonly MissionAddresses[],
  alarm: Pick<MissionAlarm, "mission">,
): SpacecraftIdentity | null {
  return missions.find((each) => each.mission === alarm.mission)?.spacecraft ?? null;
}
