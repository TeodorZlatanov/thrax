import { useEffect, useState } from "react";

import type { PlotLimit } from "./plotModel";
import { parseParameterLimits } from "./yamcsApi";

const DATABASE_TIMEOUT_MS = 10_000;
const NO_LIMITS: readonly PlotLimit[] = [];

// The spacecraft database changes only when Yamcs reloads its XTCE, so each parameter's limits
// are read once per page load.
const readLimits = new Map<string, readonly PlotLimit[]>();

async function fetchLimits(name: string, signal: AbortSignal): Promise<readonly PlotLimit[]> {
  const url = `/yamcs/api/mdb/thrax/parameters/BALKAN2/${encodeURIComponent(name)}`;
  const response = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(DATABASE_TIMEOUT_MS)]),
  });
  if (!response.ok) throw new Error(`The spacecraft database answered ${response.status}`);
  return parseParameterLimits(await response.json(), name);
}

/**
 * `name`'s warning and alarm limits from Yamcs's spacecraft database, so the XTCE stays their one
 * source. Empty until read. A failed read is tried again when `attempt` goes up (Retry) or the
 * parameter is chosen again.
 */
export function useParameterLimits(name: string, attempt: number): readonly PlotLimit[] {
  const [, setReads] = useState(0);

  useEffect(() => {
    if (readLimits.has(name)) return;
    const unmounted = new AbortController();
    fetchLimits(name, unmounted.signal)
      .then((limits) => {
        readLimits.set(name, limits);
        if (!unmounted.signal.aborted) setReads((reads) => reads + 1);
      })
      // The line is still right without its limit lines, and Yamcs not answering already shows
      // as Telemetry paused.
      .catch(() => {});
    return () => unmounted.abort();
  }, [name, attempt]);

  return readLimits.get(name) ?? NO_LIMITS;
}
