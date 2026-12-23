import { useEffect, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { PlotLimit } from "./plotModel";
import { parseParameterLimits } from "./yamcsApi";
import { askThrax } from "../session/askThrax";

const DATABASE_TIMEOUT_MS = 10_000;
const NO_LIMITS: readonly PlotLimit[] = [];

// The spacecraft database changes only when Yamcs reloads its XTCE, so each parameter's limits
// are read once per page load, keyed by the URL, which names the instance and the parameter.
const readLimits = new Map<string, readonly PlotLimit[]>();

function limitsUrl(yamcsInstance: string, name: string): string {
  return `/yamcs/api/mdb/${yamcsInstance}/parameters/BALKAN2/${encodeURIComponent(name)}`;
}

async function fetchLimits(
  url: string,
  name: string,
  signal: AbortSignal,
): Promise<readonly PlotLimit[]> {
  const response = await askThrax(url, {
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
  const url = limitsUrl(useMissionAddresses().yamcsInstance, name);

  useEffect(() => {
    if (readLimits.has(url)) return;
    const unmounted = new AbortController();
    fetchLimits(url, name, unmounted.signal)
      .then((limits) => {
        readLimits.set(url, limits);
        if (!unmounted.signal.aborted) setReads((reads) => reads + 1);
      })
      // The line is still right without its limit lines, and Yamcs not answering already shows
      // as Telemetry paused.
      .catch(() => {});
    return () => unmounted.abort();
  }, [url, name, attempt]);

  return readLimits.get(url) ?? NO_LIMITS;
}
