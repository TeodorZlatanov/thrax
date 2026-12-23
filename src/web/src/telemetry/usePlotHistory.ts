import { useEffect, useRef, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import {
  type ArchivedSeries,
  appendLiveValue,
  fetchArchivedSeries,
  mergeReread,
} from "./archivedSeries";
import { WINDOW_MS } from "./plotModel";
import type { PlotRange } from "./plotRange";
import type { TelemetryValue } from "./yamcsApi";
import { askThrax } from "../session/askThrax";

const ARCHIVE_PAGE_TIMEOUT_MS = 10_000;
const TRY_AGAIN_AFTER_MS = 10_000;

/** The plotted parameter's window, as far as it has been read. */
export type PlotHistory =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; series: ArchivedSeries };

/** A finished read, tagged with the request it answers so a stale one shows as loading. */
type Answered = { request: string; history: PlotHistory };

async function getJson(url: string, signal: AbortSignal): Promise<unknown> {
  const response = await askThrax(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(ARCHIVE_PAGE_TIMEOUT_MS)]),
  });
  if (!response.ok) throw new Error(`The archive answered ${response.status}`);
  return response.json();
}

/**
 * Read `name`'s last 24 hours from the Yamcs archive when the screen opens, when `name` changes
 * and when `attempt` goes up (Retry), then add each newer `live` value, as Yamcs sends it. When
 * Yamcs stops answering, nothing newer arrives and the series keeps what it has.
 *
 * A new `rereadKey` reads the archive again behind the plot, for what never comes as a live value:
 * dumped values, and those of an interruption. The plot keeps its series until the new read
 * answers. A read that fails is tried again every 10 seconds, so the plot recovers by itself.
 *
 * With a `range`, it reads that range once instead, and adds no live values: a past range is
 * complete as the archive holds it.
 */
export function usePlotHistory(
  name: string,
  attempt: number,
  rereadKey: string,
  live: TelemetryValue | undefined,
  nowMs: number,
  range: PlotRange | null = null,
): PlotHistory {
  const addresses = useMissionAddresses();
  // The instance is part of the request, so another mission's answer shows as loading.
  const plotted = `${addresses.yamcsInstance}/${name}#${attempt}`;
  const request = range ? `${plotted}#${range.startMs}-${range.endMs}` : plotted;
  const rangeStartMs = range?.startMs ?? null;
  const rangeEndMs = range?.endMs ?? null;
  // A range is read once: rereading brings dumped values to the live window only.
  const reread = range ? "" : rereadKey;
  const [answered, setAnswered] = useState<Answered | null>(null);
  // Read when a fetch starts, so the Sim Clock's tick doesn't refetch the archive.
  const nowRef = useRef(nowMs);
  useEffect(() => {
    nowRef.current = nowMs;
  }, [nowMs]);

  useEffect(() => {
    const unmounted = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;
    const answer = (history: PlotHistory, stopMs: number) => {
      if (unmounted.signal.aborted) return;
      setAnswered((previous) => {
        const shown = previous?.request === request ? previous.history : null;
        if (shown?.kind !== "loaded") return { request, history };
        if (history.kind !== "loaded") return previous;
        return {
          request,
          history: { kind: "loaded", series: mergeReread(history.series, shown.series, stopMs) },
        };
      });
    };
    const read = () => {
      const stopMs = nowRef.current;
      const startMs = rangeStartMs ?? stopMs - WINDOW_MS;
      const endMs = rangeEndMs ?? stopMs;
      fetchArchivedSeries(addresses, name, startMs, endMs, (url) => getJson(url, unmounted.signal))
        .then((series) => answer({ kind: "loaded", series }, stopMs))
        .catch(() => {
          if (unmounted.signal.aborted) return;
          answer({ kind: "failed" }, stopMs);
          retry = setTimeout(read, TRY_AGAIN_AFTER_MS);
        });
    };
    read();
    return () => {
      unmounted.abort();
      clearTimeout(retry);
    };
  }, [addresses, name, request, reread, rangeStartMs, rangeEndMs]);

  useEffect(() => {
    if (live === undefined || rangeStartMs !== null) return;
    setAnswered((previous) => {
      if (previous === null || previous.history.kind !== "loaded") return previous;
      const series = appendLiveValue(previous.history.series, live, nowRef.current);
      if (series === previous.history.series) return previous;
      return { request: previous.request, history: { kind: "loaded", series } };
    });
  }, [live, rangeStartMs]);

  return answered?.request === request ? answered.history : { kind: "loading" };
}
