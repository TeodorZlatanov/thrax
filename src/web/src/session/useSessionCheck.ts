import { useCallback, useEffect, useRef, useState } from "react";

import { onRefused } from "./askThrax";
import { parseSession, SESSION_URL, type SessionState } from "./sessionApi";

const CHECK_EVERY_MS = 10_000;
const ASK_AGAIN_AFTER_MS = 1_000;
const LONGEST_ANSWER_MS = 5_000;

/** What is known of this browser's session. */
export type SessionCheck = {
  /** The last answer; null before the first. */
  latest: SessionState | null;
  /** The accounts service gave no answer the last two times it was asked. */
  unreachable: boolean;
  /** The proxy answered in its place, so Thrax itself is running. */
  onlyAccountsDown: boolean;
  /** Take what signing in answered, over any check still on its way. */
  take: (state: SessionState) => void;
  checkNow: () => void;
};

function sameState(one: SessionState | null, other: SessionState): boolean {
  return JSON.stringify(one) === JSON.stringify(other);
}

/** Ask who this browser is signed in as: every 10 seconds, and as soon as a request is refused. */
export function useSessionCheck(): SessionCheck {
  const [latest, setLatest] = useState<SessionState | null>(null);
  const [failures, setFailures] = useState(0);
  const [proxyAnswered, setProxyAnswered] = useState(false);
  // Only the newest question counts: an answer from before signing in would end the session again.
  const newest = useRef(0);
  const ask = useRef(() => {});

  useEffect(() => {
    let inFlight = false;
    let again: ReturnType<typeof setTimeout> | undefined;
    async function check(): Promise<void> {
      if (inFlight) return;
      inFlight = true;
      clearTimeout(again);
      newest.current += 1;
      const asked = newest.current;
      let answered = false;
      try {
        const response = await fetch(SESSION_URL, {
          signal: AbortSignal.timeout(LONGEST_ANSWER_MS),
        });
        answered = true;
        if (!response.ok) throw new Error(`${SESSION_URL} answered ${response.status}`);
        const state = parseSession(await response.json());
        if (asked === newest.current) {
          // The same object while nothing changed, so the screens don't redraw at every check.
          setLatest((before) => (sameState(before, state) ? before : state));
          setFailures(0);
        }
      } catch {
        if (asked === newest.current) {
          setFailures((count) => count + 1);
          setProxyAnswered(answered);
          again = setTimeout(() => void check(), ASK_AGAIN_AFTER_MS);
        }
      } finally {
        inFlight = false;
      }
    }
    ask.current = () => void check();
    ask.current();
    const timer = setInterval(() => void check(), CHECK_EVERY_MS);
    const stopHearing = onRefused(() => void check());
    return () => {
      // An answer still on its way is no longer the newest.
      newest.current += 1;
      clearInterval(timer);
      clearTimeout(again);
      stopHearing();
    };
  }, []);

  const checkNow = useCallback(() => ask.current(), []);
  const take = useCallback((state: SessionState) => {
    newest.current += 1;
    setLatest(state);
    setFailures(0);
  }, []);

  const unreachable = failures >= 2;
  return { latest, unreachable, onlyAccountsDown: unreachable && proxyAnswered, take, checkNow };
}
