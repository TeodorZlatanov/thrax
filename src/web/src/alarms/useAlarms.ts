import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { type Alarm, DUMP_ALARMS, REALTIME_ALARMS } from "./alarmsApi";

/** Yamcs's active alarms, for every screen: null until Yamcs first answers. */
export type ActiveAlarms = {
  alarms: Alarm[] | null;
  lost: boolean;
};

/**
 * Hear both processors' alarm servers, live and dumped Telemetry, for the count, the notice and
 * S9.
 */
export function useAlarms(): ActiveAlarms {
  const realtime = useYamcsRecord(REALTIME_ALARMS);
  const dump = useYamcsRecord(DUMP_ALARMS);
  const alarms =
    realtime.latest === null || dump.latest === null ? null : [...realtime.latest, ...dump.latest];
  return { alarms, lost: realtime.lost || dump.lost };
}
