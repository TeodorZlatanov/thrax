import { isLost, usePoll } from "../polling/usePoll";
import { type Alarm, alarmsUrl, parseRealtimeAlarms } from "./alarmsApi";

// An alarm should reach the notice and the count within a few seconds of Yamcs raising it.
const ALARMS_POLL_MS = 5000;

/** Yamcs's active alarms, for every screen: null until Yamcs first answers. */
export type ActiveAlarms = { alarms: Alarm[] | null; lost: boolean };

/** Poll Yamcs's alarm server; the shell holds one poll for the count, the notice and S9. */
export function useAlarms(): ActiveAlarms {
  const realtime = usePoll(alarmsUrl("realtime"), ALARMS_POLL_MS, parseRealtimeAlarms);
  return { alarms: realtime.latest, lost: isLost(realtime) };
}
