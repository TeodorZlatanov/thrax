import { useEffect, useState } from "react";

import { type GroundStation, parseStations } from "./flightDynamicsApi";

const RETRY_EVERY_MS = 10_000;
const TIMEOUT_MS = 3000;

/** The station catalogue as the UI has it: none yet, loaded, or failing and being retried. */
export type StationsLoad = {
  stations: GroundStation[];
  status: "loading" | "loaded" | "unavailable";
};

/** Fetch the stations once; until they arrive, retry every 10 s. They change only on a restart. */
export function useStations(): StationsLoad {
  const [load, setLoad] = useState<StationsLoad>({ stations: [], status: "loading" });

  useEffect(() => {
    const unmounted = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;
    const attempt = async () => {
      try {
        const signal = AbortSignal.any([unmounted.signal, AbortSignal.timeout(TIMEOUT_MS)]);
        const response = await fetch("/api/fd/stations", { signal });
        if (!response.ok) throw new Error(`/api/fd/stations answered ${response.status}`);
        const stations = parseStations(await response.json());
        setLoad({ stations, status: "loaded" });
      } catch {
        if (unmounted.signal.aborted) return;
        setLoad({ stations: [], status: "unavailable" });
        retry = setTimeout(() => void attempt(), RETRY_EVERY_MS);
      }
    };
    void attempt();
    return () => {
      unmounted.abort();
      clearTimeout(retry);
    };
  }, []);

  return load;
}
