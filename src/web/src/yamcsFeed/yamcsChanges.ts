import { type MissionAddresses, opsMissionUrl } from "../mission/missionAddresses";
import { isMadeBy, type MadeBy } from "../names/madeBy";
import { usePoll } from "../polling/usePoll";

const YAMCS_CHANGES_PATH = "/api/ops/yamcs-changes";
const YAMCS_CHANGES_POLL_MS = 10_000;

const ACTIONS = ["release", "remove", "acknowledge", "shelve", "unshelve"] as const;

/** What someone did in Yamcs, which has no accounts and so can't say who. */
export type YamcsAction = (typeof ACTIONS)[number];

/** One change someone made in Yamcs, to a Command or to an alarm. */
export type YamcsChange = {
  mission: string;
  action: YamcsAction;
  command_id: string | null;
  alarm_name: string | null;
  alarm_seq_num: number | null;
  at: string;
  by: MadeBy | null;
};

function isChange(value: unknown): value is YamcsChange {
  const change = value as Record<string, unknown> | null;
  return (
    typeof change === "object" &&
    typeof change?.mission === "string" &&
    ACTIONS.includes(change.action as YamcsAction) &&
    (change.command_id === null || typeof change.command_id === "string") &&
    (change.alarm_name === null || typeof change.alarm_name === "string") &&
    (change.alarm_seq_num === null || typeof change.alarm_seq_num === "number") &&
    !Number.isNaN(Date.parse(String(change.at))) &&
    isMadeBy(change.by)
  );
}

/** Check ops's list of the changes made in Yamcs, newest first. */
export function parseYamcsChanges(body: unknown): YamcsChange[] {
  if (!Array.isArray(body) || !body.every(isChange)) throw new Error("Not changes in Yamcs");
  return body;
}

/** The newest changes made in Yamcs; `refreshKey` asks again when what they are about changes. */
export function useYamcsChanges(
  addresses: Pick<MissionAddresses, "mission">,
  refreshKey: string,
): readonly YamcsChange[] {
  const poll = usePoll(
    opsMissionUrl(addresses, YAMCS_CHANGES_PATH),
    YAMCS_CHANGES_POLL_MS,
    parseYamcsChanges,
    { refreshKey },
  );
  return poll.latest ?? [];
}

/** Who last did `action` to a Command; null when nobody is known to. */
export function whoChangedCommand(
  changes: readonly YamcsChange[],
  action: "release" | "remove",
  commandId: string,
): MadeBy | null {
  return (
    changes.find((each) => each.action === action && each.command_id === commandId)?.by ?? null
  );
}

/**
 * Who last did `action` to an alarm; null when nobody is known to. Yamcs counts a parameter's
 * alarms again after a restart, so a change from before this one was raised is another's.
 */
export function whoChangedAlarm(
  changes: readonly YamcsChange[],
  action: "acknowledge" | "shelve",
  alarm: { mission: string; name: string; seqNum: number; triggeredAt: string },
): MadeBy | null {
  const raisedMs = Date.parse(alarm.triggeredAt);
  return (
    changes.find(
      (each) =>
        each.action === action &&
        each.mission === alarm.mission &&
        each.alarm_name === alarm.name &&
        each.alarm_seq_num === alarm.seqNum &&
        Date.parse(each.at) >= raisedMs,
    )?.by ?? null
  );
}
