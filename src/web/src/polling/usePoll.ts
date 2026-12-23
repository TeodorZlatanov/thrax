import { useEffect, useState } from "react";
import { askThrax } from "../session/askThrax";

/** The state of one polled endpoint. */
export type Poll<T> = {
  /** The last good answer, kept while the endpoint is failing. */
  latest: T | null;
  /**
   * When the oldest request still without a good answer was sent (ms since the epoch), or null
   * once one is answered. Measuring from the request, not from the last answer, keeps a poll
   * slower than `LOST_AFTER_MS` from looking lost each time it asks again.
   */
  waitingSinceMs: number | null;
  /** When the poll last ticked; it ticks every interval, so the caller re-renders. */
  checkedAtMs: number;
};

/** How long a request may go without a good answer before the UI calls the endpoint lost. */
export const LOST_AFTER_MS = 3000;

/** How soon a failed request is asked again, when the next poll is further off. */
const ASK_AGAIN_AFTER_MS = 2000;

/** The longest an endpoint polled rarely may take to answer. */
const LONGEST_ANSWER_MS = 30_000;

/** Whether a request to a polled endpoint has gone `LOST_AFTER_MS` without a good answer. */
export function isLost(poll: Poll<unknown>): boolean {
  return poll.waitingSinceMs !== null && poll.checkedAtMs - poll.waitingSinceMs >= LOST_AFTER_MS;
}

/** Options for `usePoll`. */
export type PollOptions = {
  /** A change asks again at once, for an answer known to be out of date. */
  refreshKey?: string;
};

/**
 * Poll `url` every `everyMs`, checking each answer with `parse` (which throws on a bad shape).
 * `parse` must be a stable function, such as one defined at module level. A `url` of null
 * pauses polling and keeps the last answer.
 */
export function usePoll<T>(
  url: string | null,
  everyMs: number,
  parse: (body: unknown) => T,
  { refreshKey }: PollOptions = {},
): Poll<T> {
  const [poll, setPoll] = useState<Poll<T>>(() => {
    const now = Date.now();
    return { latest: null, waitingSinceMs: now, checkedAtMs: now };
  });

  useEffect(() => {
    if (url === null) return;
    let cancelled = false;
    let inFlight = false;
    const unmounted = new AbortController();
    let lostCheck: ReturnType<typeof setTimeout> | undefined;
    let askAgain: ReturnType<typeof setTimeout> | undefined;
    const attempt = async () => {
      if (inFlight) return;
      inFlight = true;
      const sentAtMs = Date.now();
      setPoll((previous) =>
        previous.waitingSinceMs === null ? { ...previous, waitingSinceMs: sentAtMs } : previous,
      );
      // A poll slower than LOST_AFTER_MS doesn't tick in time to show the endpoint lost. The check
      // counts from the first request without an answer, so asking again doesn't put it off.
      lostCheck ??= setTimeout(() => {
        lostCheck = undefined;
        if (!cancelled) setPoll((previous) => ({ ...previous, checkedAtMs: Date.now() }));
      }, LOST_AFTER_MS);
      try {
        // A slow answer still counts, so a request may run until the endpoint would be lost.
        const timeoutMs = Math.min(Math.max(everyMs, LOST_AFTER_MS), LONGEST_ANSWER_MS);
        const signal = AbortSignal.any([unmounted.signal, AbortSignal.timeout(timeoutMs)]);
        const response = await askThrax(url, { signal });
        if (!response.ok) throw new Error(`${url} answered ${response.status}`);
        const latest = parse(await response.json());
        if (cancelled) return;
        clearTimeout(lostCheck);
        lostCheck = undefined;
        setPoll({ latest, waitingSinceMs: null, checkedAtMs: Date.now() });
      } catch {
        // Nothing to record: the missing answer shows as a growing gap since waitingSinceMs.
        if (!cancelled && everyMs > ASK_AGAIN_AFTER_MS) {
          clearTimeout(askAgain);
          askAgain = setTimeout(() => void attempt(), ASK_AGAIN_AFTER_MS);
        }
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
      clearTimeout(lostCheck);
      clearTimeout(askAgain);
    };
  }, [url, everyMs, parse, refreshKey]);

  return poll;
}
