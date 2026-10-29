import { useEffect, useRef, useState } from "react";

import { type ArchivedSeries, appendLiveValue, fetchArchivedSeries } from "./archivedSeries";
import { WINDOW_MS } from "./plotModel";
import type { TelemetryValue } from "./yamcsApi";

const ARCHIVE_PAGE_TIMEOUT_MS = 10_000;

/** The plotted parameter's last 24 hours, as far as they have been read. */
export type PlotHistory =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; series: ArchivedSeries };

/** A finished read, tagged with the request it answers so a stale one shows as loading. */
type Answered = { request: string; history: PlotHistory };

async function getJson(url: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(ARCHIVE_PAGE_TIMEOUT_MS)]),
  });
  if (!response.ok) throw new Error(`The archive answered ${response.status}`);
  return response.json();
}

/**
 * Read `name`'s last 24 hours from the Yamcs archive when the screen opens, when `name` changes
 * and when `attempt` goes up (Retry), then add each newer value from the realtime poll. When
 * Yamcs stops answering, nothing newer arrives and the series keeps what it has.
 */
export function usePlotHistory(
  name: string,
  attempt: number,
  live: TelemetryValue | undefined,
  nowMs: number,
): PlotHistory {
  const request = `${name}#${attempt}`;
  const [answered, setAnswered] = useState<Answered | null>(null);
  // Read when a fetch starts, so the Sim Clock's tick doesn't refetch the archive.
  const nowRef = useRef(nowMs);
  useEffect(() => {
    nowRef.current = nowMs;
  }, [nowMs]);

  useEffect(() => {
    const unmounted = new AbortController();
    const stopMs = nowRef.current;
    const answer = (history: PlotHistory) => {
      if (!unmounted.signal.aborted) setAnswered({ request, history });
    };
    fetchArchivedSeries(name, stopMs - WINDOW_MS, stopMs, (url) => getJson(url, unmounted.signal))
      .then((series) => answer({ kind: "loaded", series }))
      .catch(() => answer({ kind: "failed" }));
    return () => unmounted.abort();
  }, [name, request]);

  useEffect(() => {
    if (live === undefined) return;
    setAnswered((previous) => {
      if (previous === null || previous.history.kind !== "loaded") return previous;
      const series = appendLiveValue(previous.history.series, live, nowRef.current);
      if (series === previous.history.series) return previous;
      return { request: previous.request, history: { kind: "loaded", series } };
    });
  }, [live]);

  return answered?.request === request ? answered.history : { kind: "loading" };
}
