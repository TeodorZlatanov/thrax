import { useEffect, useRef, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { parsePassDetail, type SkyPathPoint } from "../passes/passesApi";
import { askThrax } from "../session/askThrax";

/** How long to wait before asking again for a pass detail that couldn't be fetched. */
const RETRY_AFTER_MS = 10_000;
const REQUEST_TIMEOUT_MS = 5000;

type SkyPaths = ReadonlyMap<string, readonly SkyPathPoint[]>;

/**
 * Fetch the sky path of each pass in `passIds` once, and keep it while the pass id stays wanted.
 * A pass that ends, or is replaced by a new prediction, is dropped when the next path arrives.
 * A failed fetch is retried every `RETRY_AFTER_MS` while the pass is still wanted.
 */
export function useSkyPaths(passIds: readonly string[]): SkyPaths {
  const [paths, setPaths] = useState<SkyPaths>(() => new Map());
  const passesUrl = `${useMissionAddresses().flightDynamics}/passes`;
  const fetched = useRef(new Set<string>());
  // A key, so a new array holding the same ids each render doesn't fetch again.
  const wantedKey = [...passIds].sort().join(" ");

  useEffect(() => {
    const wanted = new Set(wantedKey === "" ? [] : wantedKey.split(" "));
    for (const passId of fetched.current) {
      if (!wanted.has(passId)) fetched.current.delete(passId);
    }
    const stopped = new AbortController();
    const retries: ReturnType<typeof setTimeout>[] = [];

    const fetchSkyPath = async (passId: string) => {
      try {
        const response = await askThrax(`${passesUrl}/${encodeURIComponent(passId)}`, {
          signal: AbortSignal.any([stopped.signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]),
        });
        if (!response.ok) throw new Error(`Flight Dynamics answered ${response.status}`);
        const detail = parsePassDetail(await response.json());
        if (!stopped.signal.aborted) {
          fetched.current.add(passId);
          setPaths((previous) =>
            new Map([...previous].filter(([kept]) => wanted.has(kept))).set(
              passId,
              detail.sky_path,
            ),
          );
        }
      } catch {
        // The plot draws without its path meanwhile; the next try may find Flight Dynamics back.
        if (!stopped.signal.aborted)
          retries.push(setTimeout(() => fetchSkyPath(passId), RETRY_AFTER_MS));
      }
    };

    for (const passId of wanted) {
      if (!fetched.current.has(passId)) void fetchSkyPath(passId);
    }
    return () => {
      stopped.abort();
      retries.forEach(clearTimeout);
    };
  }, [passesUrl, wantedKey]);

  return paths;
}
