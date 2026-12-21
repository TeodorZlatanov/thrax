import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { COMMAND_HISTORY, NEXT_PASS_QUEUE, VERIFICATION_REPORTS } from "./commandingApi";
import { historyRows } from "./commandingView";

/** The last 24 hours' Commands as rows, newest first, with the next-pass queue they are told by. */
export function useCommandHistory(nowMs: number) {
  const history = useYamcsRecord(COMMAND_HISTORY);
  const queue = useYamcsRecord(NEXT_PASS_QUEUE);
  const reports = useYamcsRecord(VERIFICATION_REPORTS);
  const held = queue.latest && new Set(queue.latest.map((command) => command.id));
  return {
    /** Null before Yamcs answers. */
    rows: history.latest && historyRows(history.latest, nowMs, held, reports.latest ?? []),
    queue,
    historyLost: history.lost,
  };
}
