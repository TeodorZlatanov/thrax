import { useEffect, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { yamcsFeed } from "../yamcsFeed/yamcsFeed";
import { CURRENT_VALUE_NAMES } from "./parameters";
import { useArchivedValues } from "./useArchivedValues";
import { type FeedValues, readFeedValues, type TelemetrySnapshot } from "./yamcsApi";

/** The newest value of every parameter the screens show, and whether Yamcs can be heard. */
export type CurrentValues = {
  /** What to show: the realtime values, or the archive's newest when Yamcs has none. */
  snapshot: TelemetrySnapshot | null;
  /** The realtime values alone; null before Yamcs first answers. */
  live: TelemetrySnapshot | null;
  /** Nothing can be heard from Yamcs, or what it sends can't be read. */
  lost: boolean;
  /** How often the feed started over, after which the archive may hold what was missed. */
  restarts: number;
};

type Heard = {
  /** Whose values these are: another mission's are never shown. */
  instance: string;
  values: FeedValues | null;
  starts: number;
  silent: boolean;
  unreadable: boolean;
};

function nothingHeard(instance: string): Heard {
  return { instance, values: null, starts: 0, silent: false, unreadable: false };
}

/** Hear the mission's current values from Yamcs, as each packet arrives. */
export function useCurrentValues(): CurrentValues {
  const { yamcsInstance } = useMissionAddresses();
  const [state, setState] = useState<Heard>(() => nothingHeard(yamcsInstance));
  useEffect(() => {
    const change = (changed: (heard: Heard) => Partial<Heard>) =>
      setState((previous) => {
        const heard = previous.instance === yamcsInstance ? previous : nothingHeard(yamcsInstance);
        return { ...heard, ...changed(heard) };
      });
    const options = {
      instance: yamcsInstance,
      processor: "realtime",
      id: CURRENT_VALUE_NAMES.map((name) => ({ name: `/BALKAN2/${name}` })),
      sendFromCache: true,
      abortOnInvalid: false,
      updateOnExpiration: false,
      action: "REPLACE",
    };
    return yamcsFeed.subscribe("parameters", options, {
      onLost: (silent) => change(() => ({ silent })),
      onData: (data) =>
        change((heard) => {
          try {
            const { values, started } = readFeedValues(heard.values, data);
            return { values, starts: heard.starts + (started ? 1 : 0), unreadable: false };
          } catch {
            return { unreadable: true };
          }
        }),
    });
  }, [yamcsInstance]);

  const heard = state.instance === yamcsInstance ? state : nothingHeard(yamcsInstance);
  const live = heard.values?.snapshot ?? null;
  const realtimeEmpty = live !== null && Object.keys(live).length === 0;
  const archived = useArchivedValues(realtimeEmpty);
  const archivedAny = archived !== null && Object.keys(archived).length > 0;
  return {
    snapshot: realtimeEmpty && archivedAny ? archived : live,
    live,
    lost: heard.silent || heard.unreadable,
    restarts: Math.max(heard.starts - 1, 0),
  };
}
