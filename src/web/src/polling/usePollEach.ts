import { useEffect, useState } from "react";

import { LOST_AFTER_MS, type Poll, type PollOptions } from "./usePoll";
import { askThrax } from "../session/askThrax";

/** One of the addresses polled together, and what its answer is known by. */
export type KeyedRequest = { key: string; url: string };

/** One address's last good answer; `lost` when it didn't answer this time. */
export type KeyedAnswer<T> = { key: string; answer: T; lost: boolean };

/** Options for `usePollEach`. */
export type PollEachOptions = PollOptions & {
  /** Answer with those that did answer, keeping the last of those that didn't as `lost`. */
  partial?: boolean;
};

const ASK_AGAIN_AFTER_MS = 2000;

/**
 * Poll several addresses of one shape together, such as each spacecraft's. The answer is known
 * once they have all answered, so a list joined from them never misses one silently, unless
 * `partial` says each stands alone. `parse` must
 * be a stable function. Null pauses polling and keeps the last answer.
 */
export function usePollEach<T>(
  requests: readonly KeyedRequest[] | null,
  everyMs: number,
  parse: (body: unknown) => T,
  { refreshKey, partial = false }: PollEachOptions = {},
): Poll<KeyedAnswer<T>[]> {
  const [poll, setPoll] = useState<Poll<KeyedAnswer<T>[]>>(() => {
    const now = Date.now();
    return { latest: null, waitingSinceMs: now, checkedAtMs: now };
  });
  const wanted = requests === null || requests.length === 0 ? null : JSON.stringify(requests);

  useEffect(() => {
    if (wanted === null) return;
    const asked = JSON.parse(wanted) as KeyedRequest[];
    const stopped = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const attempt = async () => {
      const sentAtMs = Date.now();
      setPoll((previous) => ({
        ...previous,
        waitingSinceMs: previous.waitingSinceMs ?? sentAtMs,
        checkedAtMs: sentAtMs,
      }));
      const lostCheck = setTimeout(
        () => setPoll((previous) => ({ ...previous, checkedAtMs: Date.now() })),
        LOST_AFTER_MS,
      );
      let wait = everyMs;
      try {
        const signal = AbortSignal.any([
          stopped.signal,
          AbortSignal.timeout(Math.min(Math.max(everyMs, LOST_AFTER_MS), 30_000)),
        ]);
        const ask = async ({ key, url }: KeyedRequest): Promise<KeyedAnswer<T>> => {
          const response = await askThrax(url, { signal });
          if (!response.ok) throw new Error(`${url} answered ${response.status}`);
          return { key, answer: parse(await response.json()), lost: false };
        };
        const asking = asked.map(ask);
        const settled = await Promise.allSettled(asking);
        if (stopped.signal.aborted) return;
        const answered = settled.flatMap((each) =>
          each.status === "fulfilled" ? [each.value] : [],
        );
        if (answered.length < asked.length && (!partial || answered.length === 0)) {
          throw new Error("Not every address answered");
        }
        setPoll((previous) => ({
          latest: asked.flatMap(({ key }) => {
            const now = answered.find((each) => each.key === key);
            if (now) return [now];
            const before = previous.latest?.find((each) => each.key === key);
            return before ? [{ ...before, lost: true }] : [];
          }),
          waitingSinceMs: null,
          checkedAtMs: Date.now(),
        }));
      } catch {
        // The missing answer shows as a growing gap since waitingSinceMs.
        wait = Math.min(everyMs, ASK_AGAIN_AFTER_MS);
      } finally {
        clearTimeout(lostCheck);
        if (!stopped.signal.aborted) timer = setTimeout(() => void attempt(), wait);
      }
    };
    void attempt();
    return () => {
      stopped.abort();
      clearTimeout(timer);
    };
  }, [wanted, everyMs, parse, partial, refreshKey]);

  return poll;
}
