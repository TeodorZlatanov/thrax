import { useEffect, useRef, useState } from "react";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "./passesApi";
import "./PassNotices.css";
import { crossedPassEvents, type PassNotice } from "./passStatus";

const SHOW_FOR_MS = 5000;
// A longer step than this is a jump (a sleeping tab, the clock feed coming back), not a crossing
// the Operator watched, so it gives no notices.
const LONGEST_LIVE_STEP_MS = 10_000;

/** The pass started and pass ended notices, kept for 5 s each. */
function usePassNotices(
  answer: PassesAnswer | null,
  nowMs: number,
  stations: readonly GroundStation[],
): PassNotice[] {
  const [notices, setNotices] = useState<PassNotice[]>([]);
  const previousMs = useRef<number | null>(null);

  useEffect(() => {
    const fromMs = previousMs.current;
    previousMs.current = nowMs;
    if (fromMs === null || answer?.kind !== "passes") return;
    if (nowMs <= fromMs || nowMs - fromMs > LONGEST_LIVE_STEP_MS) return;
    const fresh = crossedPassEvents(answer.passes, fromMs, nowMs, stations);
    if (fresh.length === 0) return;
    setNotices((shown) => [...shown, ...fresh]);
    const freshIds = new Set(fresh.map((notice) => notice.id));
    setTimeout(
      () => setNotices((shown) => shown.filter((notice) => !freshIds.has(notice.id))),
      SHOW_FOR_MS,
    );
  }, [answer, nowMs, stations]);

  return notices;
}

type PassNoticesProps = {
  answer: PassesAnswer | null;
  nowMs: number;
  stations: readonly GroundStation[];
};

/** Top-centre notices at each AOS and LOS the Sim Clock crosses while the page is open. */
export function PassNotices({ answer, nowMs, stations }: PassNoticesProps) {
  const notices = usePassNotices(answer, nowMs, stations);
  return (
    <div className="pass-notices" role="status" aria-live="polite">
      {notices.map((notice) => (
        <p key={notice.id} className="pass-notice">
          <span
            className={`status-dot ${notice.kind === "started" ? "nominal" : "info"}`}
            aria-hidden="true"
          />
          {notice.text}
        </p>
      ))}
    </div>
  );
}
