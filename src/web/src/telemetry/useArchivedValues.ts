import { useEffect, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { MODE_PARAMETERS, PARAMETERS } from "./parameters";
import { parseBatchGet, type TelemetrySnapshot } from "./yamcsApi";

const ARCHIVE_POLL_MS = 10_000;

/** Fetch each parameter's newest value from the Yamcs archive, as one snapshot. */
async function lastArchivedValues(
  yamcsInstance: string,
  signal: AbortSignal,
): Promise<TelemetrySnapshot> {
  const newest = await Promise.all(
    [...PARAMETERS.map((parameter) => parameter.name), ...MODE_PARAMETERS].map(async (name) => {
      const response = await fetch(
        `/yamcs/api/archive/${yamcsInstance}/parameters/BALKAN2/${name}?limit=1&order=desc`,
        { signal },
      );
      if (!response.ok) throw new Error(`The archive answered ${response.status}`);
      const body = (await response.json()) as { parameter?: unknown[] };
      return body.parameter?.[0];
    }),
  );
  return parseBatchGet({ value: newest.filter((entry) => entry !== undefined) });
}

/**
 * The newest archived values, fetched while `wanted`. Yamcs's realtime cache starts empty when
 * Yamcs restarts, so without these the screen would claim no Telemetry had ever arrived.
 */
export function useArchivedValues(wanted: boolean): TelemetrySnapshot | null {
  const [snapshot, setSnapshot] = useState<TelemetrySnapshot | null>(null);
  const { yamcsInstance } = useMissionAddresses();

  useEffect(() => {
    if (!wanted) return;
    const unmounted = new AbortController();
    const load = async () => {
      try {
        const loaded = await lastArchivedValues(yamcsInstance, unmounted.signal);
        if (!unmounted.signal.aborted) setSnapshot(loaded);
      } catch {
        // The realtime poll already shows Yamcs as not answering.
      }
    };
    void load();
    const timer = setInterval(load, ARCHIVE_POLL_MS);
    return () => {
      unmounted.abort();
      clearInterval(timer);
    };
  }, [wanted, yamcsInstance]);

  return wanted ? snapshot : null;
}
