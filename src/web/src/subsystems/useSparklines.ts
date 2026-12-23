import { useEffect, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { parseSparkSamples, type SparkSample } from "./subsystemsView";
import { askThrax } from "../session/askThrax";

/** The sparklines' window: the last 2 hours. */
export const SPARKLINE_WINDOW_MS = 2 * 3600_000;
/** Buckets across the window: one a minute, as many as the card's width can show. */
export const SPARKLINE_BUCKETS = 120;
const REFRESH_MS = 30_000;

/** Each parameter's last 2 hours from Yamcs's downsampled archive, refreshed every 30 s. */
export function useSparklines(
  names: readonly string[],
  nowMs: number,
): { series: Record<string, SparkSample[]>; endMs: number } | null {
  const [loaded, setLoaded] = useState<{
    series: Record<string, SparkSample[]>;
    endMs: number;
  } | null>(null);
  const key = names.join(",");
  const { yamcsInstance } = useMissionAddresses();
  // The window's end moves on each refresh, not each second, so the paths stay put between.
  const refresh = Math.floor(nowMs / REFRESH_MS);

  useEffect(() => {
    const aborted = new AbortController();
    const endMs = refresh * REFRESH_MS;
    const query = new URLSearchParams({
      start: new Date(endMs - SPARKLINE_WINDOW_MS).toISOString(),
      stop: new Date(endMs).toISOString(),
      count: String(SPARKLINE_BUCKETS),
    });
    const load = async () => {
      const entries = await Promise.all(
        key.split(",").map(async (name) => {
          const response = await askThrax(
            `/yamcs/api/archive/${yamcsInstance}/parameters/BALKAN2/${name}/samples?${query}`,
            { signal: aborted.signal },
          );
          if (!response.ok) throw new Error(`The archive answered ${response.status}`);
          return [name, parseSparkSamples(await response.json())] as const;
        }),
      );
      if (!aborted.signal.aborted) setLoaded({ series: Object.fromEntries(entries), endMs });
    };
    load().catch(() => {
      // The Yamcs feed shows the cards that Yamcs isn't answering; the last lines stay.
    });
    return () => aborted.abort();
  }, [key, refresh, yamcsInstance]);

  return loaded;
}
