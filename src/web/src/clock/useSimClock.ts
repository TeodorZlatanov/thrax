import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import { browserClockReading, type ClockReading, parseClockReading } from "./formatSimClock";

const POLL_MS = 1000;

/** What the top bar shows: the Sim Clock, or browser time once the feed has been lost for 3 s. */
export type SimClockDisplay =
  | { status: "live"; reading: ClockReading }
  | { status: "connecting" }
  | { status: "lost"; reading: ClockReading };

/** Poll the Sim Clock once a second and decide what the top bar shows. */
export function useSimClock(): SimClockDisplay {
  const poll = usePoll(`${useMissionAddresses().sim}/clock`, POLL_MS, parseClockReading);
  if (isLost(poll))
    return { status: "lost", reading: browserClockReading(new Date(poll.checkedAtMs)) };
  // A failure shorter than 3 s keeps the last reading rather than flickering.
  if (poll.latest) return { status: "live", reading: poll.latest };
  return { status: "connecting" };
}
