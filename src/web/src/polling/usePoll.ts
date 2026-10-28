import { useEffect, useState } from "react";

/** The state of one polled endpoint. */
export type Poll<T> = {
  /** The last good answer, kept while the endpoint is failing. */
  latest: T | null;
  /** When the last good answer arrived, or when polling began if none has (ms since the epoch). */
  lastAnswerAtMs: number;
  /** When the poll last ticked; it ticks every interval, so the caller re-renders. */
  checkedAtMs: number;
};

/** How long an endpoint may go without answering before the UI calls it lost. */
export const LOST_AFTER_MS = 3000;

/** Whether a polled endpoint has gone `LOST_AFTER_MS` without a good answer. */
export function isLost(poll: Poll<unknown>): boolean {
  return poll.checkedAtMs - poll.lastAnswerAtMs >= LOST_AFTER_MS;
}

/**
 * Poll `url` every `everyMs`, checking each answer with `parse` (which throws on a bad shape).
 * `parse` must be a stable function, such as one defined at module level. A change of
 * `refreshKey` asks again at once, for an answer known to be out of date. A `url` of null
 * pauses polling and keeps the last answer.
 */
export function usePoll<T>(
  url: string | null,
  everyMs: number,
  parse: (body: unknown) => T,
  refreshKey?: string,
): Poll<T> {
  const [poll, setPoll] = useState<Poll<T>>(() => {
    const now = Date.now();
    return { latest: null, lastAnswerAtMs: now, checkedAtMs: now };
  });

  useEffect(() => {
    if (url === null) return;
    let cancelled = false;
    let inFlight = false;
    const unmounted = new AbortController();
    const attempt = async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        // A slow answer still counts, so a request may run until the endpoint would be lost.
        const timeoutMs = Math.max(everyMs, LOST_AFTER_MS);
        const signal = AbortSignal.any([unmounted.signal, AbortSignal.timeout(timeoutMs)]);
        const response = await fetch(url, { signal });
        if (!response.ok) throw new Error(`${url} answered ${response.status}`);
        const latest = parse(await response.json());
        const now = Date.now();
        if (!cancelled) setPoll({ latest, lastAnswerAtMs: now, checkedAtMs: now });
      } catch {
        // Nothing to record: the missing answer shows as a growing gap since lastAnswerAtMs.
      } finally {
        inFlight = false;
      }
    };
    const tick = () => {
      if (!cancelled) setPoll((previous) => ({ ...previous, checkedAtMs: Date.now() }));
      void attempt();
    };
    void attempt();
    const timer = setInterval(tick, everyMs);
    return () => {
      cancelled = true;
      unmounted.abort();
      clearInterval(timer);
    };
  }, [url, everyMs, parse, refreshKey]);

  return poll;
}
