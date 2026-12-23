import { useEffect, useState } from "react";

import { timeLeft } from "./accountFields";

/** Counts down to a moment after too many tries: "11:42", and null once it has passed. */
export function useTimeLeft(): [string | null, (untilMs: number) => void] {
  const [untilMs, setUntilMs] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (untilMs === null) return undefined;
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [untilMs]);

  const waitUntil = (until: number) => {
    setNowMs(Date.now());
    setUntilMs(until);
  };
  return [untilMs === null ? null : timeLeft(untilMs, nowMs), waitUntil];
}
