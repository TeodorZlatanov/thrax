import { useState } from "react";

import { type Poll, usePoll } from "./usePoll";

// Often enough that a stopped Flight Dynamics greys the predictions within 10 s (the next ask,
// then LOST_AFTER_MS without an answer), and new ones after an element set arrives show up
// without being asked for.
const PREDICTIONS_POLL_MS = 7000;
// While the first prediction runs, which takes about a second.
const COMPUTING_POLL_MS = 2000;

/**
 * Poll one of Flight Dynamics' predictions (the passes or the eclipses): every 7 s, or every
 * 2 s until the first prediction is in.
 */
export function usePredictionPoll<T extends { kind: string }>(
  url: string,
  parse: (body: unknown) => T,
): Poll<T> {
  const [everyMs, setEveryMs] = useState(COMPUTING_POLL_MS);
  const poll = usePoll(url, everyMs, parse);
  const waiting = poll.latest === null || poll.latest.kind === "computing";
  const wanted = waiting ? COMPUTING_POLL_MS : PREDICTIONS_POLL_MS;
  // Adjusting state during render, from the previous answer, as React documents for this case.
  if (wanted !== everyMs) setEveryMs(wanted);
  return poll;
}
