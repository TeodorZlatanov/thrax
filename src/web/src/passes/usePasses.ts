import { useState } from "react";

import { type Poll, usePoll } from "../polling/usePoll";
import { type PassesAnswer, parsePasses } from "./passesApi";

// Often enough that a stopped Flight Dynamics greys the list within 10 s, and new predictions
// after an element set arrives show up without being asked for.
const PASSES_POLL_MS = 10_000;
// While the first prediction runs, which takes about a second.
const COMPUTING_POLL_MS = 2000;

/** Poll the pass predictions: every 10 s, or every 2 s until the first prediction is in. */
export function usePasses(): Poll<PassesAnswer> {
  const [everyMs, setEveryMs] = useState(COMPUTING_POLL_MS);
  const poll = usePoll("/api/fd/passes", everyMs, parsePasses);
  const waiting = poll.latest === null || poll.latest.kind === "computing";
  const wanted = waiting ? COMPUTING_POLL_MS : PASSES_POLL_MS;
  // Adjusting state during render, from the previous answer, as React documents for this case.
  if (wanted !== everyMs) setEveryMs(wanted);
  return poll;
}
