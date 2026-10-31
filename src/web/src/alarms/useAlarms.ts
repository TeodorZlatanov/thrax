import { useCallback, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import { type Alarm, alarmsUrl, parseDumpAlarms, parseRealtimeAlarms } from "./alarmsApi";

// An alarm should reach the notice and the count within a few seconds of Yamcs raising it.
const ALARMS_POLL_MS = 5000;

/** Yamcs's active alarms, for every screen: null until Yamcs first answers. */
export type ActiveAlarms = {
  alarms: Alarm[] | null;
  lost: boolean;
  /** Ask again at once, after an acknowledgement changed what Yamcs holds. */
  refresh: () => void;
};

/**
 * Poll both processors' alarm servers, live and dumped Telemetry; the shell holds one poll for
 * the count, the notice and S9.
 */
export function useAlarms(): ActiveAlarms {
  const [changes, setChanges] = useState(0);
  const refresh = useCallback(() => setChanges((count) => count + 1), []);
  const refreshKey = String(changes);
  const addresses = useMissionAddresses();
  const realtime = usePoll(alarmsUrl(addresses, "realtime"), ALARMS_POLL_MS, parseRealtimeAlarms, {
    refreshKey,
  });
  const dump = usePoll(alarmsUrl(addresses, "dump"), ALARMS_POLL_MS, parseDumpAlarms, {
    refreshKey,
  });
  const alarms =
    realtime.latest === null || dump.latest === null ? null : [...realtime.latest, ...dump.latest];
  return { alarms, lost: isLost(realtime) || isLost(dump), refresh };
}
