import { type ReactNode, useEffect, useRef, useState } from "react";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "./passesApi";
import type { GreyingContext } from "./passGreying";
import "./PassNotices.css";
import { crossedPassEvents, type PassNotice } from "./passStatus";

const SHOW_FOR_MS = 5000;
// A longer step than this is a jump (a sleeping tab, the clock feed coming back), not a crossing
// the Operator watched, so it gives no notices.
const LONGEST_LIVE_STEP_MS = 10_000;

/** The pass started, pass ended and Prime station notices, kept for 5 s each. */
function usePassNotices(
  answer: PassesAnswer | null,
  nowMs: number,
  stations: readonly GroundStation[],
  primeNotice: PassNotice | null,
  greying: GreyingContext,
): PassNotice[] {
  const [notices, setNotices] = useState<PassNotice[]>([]);
  const previousMs = useRef<number | null>(null);

  // Adjusting state during render, from the new notice, as React documents for this case.
  const [shownPrimeId, setShownPrimeId] = useState<string | null>(null);
  if (primeNotice && primeNotice.id !== shownPrimeId) {
    setShownPrimeId(primeNotice.id);
    setNotices((shown) => [...shown, primeNotice]);
  }
  useEffect(() => {
    if (!primeNotice) return;
    // Not cleared on a newer notice, so each one still goes after its own 5 s.
    setTimeout(
      () => setNotices((shown) => shown.filter((notice) => notice.id !== primeNotice.id)),
      SHOW_FOR_MS,
    );
  }, [primeNotice]);

  useEffect(() => {
    const fromMs = previousMs.current;
    previousMs.current = nowMs;
    if (fromMs === null || answer?.kind !== "passes") return;
    if (nowMs <= fromMs || nowMs - fromMs > LONGEST_LIVE_STEP_MS) return;
    const fresh = crossedPassEvents(answer.passes, fromMs, nowMs, stations, greying);
    if (fresh.length === 0) return;
    setNotices((shown) => [...shown, ...fresh]);
    const freshIds = new Set(fresh.map((notice) => notice.id));
    setTimeout(
      () => setNotices((shown) => shown.filter((notice) => !freshIds.has(notice.id))),
      SHOW_FOR_MS,
    );
  }, [answer, nowMs, stations, greying]);

  return notices;
}

type PassNoticesProps = {
  answer: PassesAnswer | null;
  nowMs: number;
  stations: readonly GroundStation[];
  /** A change of Prime station to show; each notice id is shown once. */
  primeNotice: PassNotice | null;
  /** Whether the stations are Offline: a greyed pass gives no notices. */
  greying: GreyingContext;
  /** Notices that stay until dismissed, shown first. */
  children?: ReactNode;
};

/**
 * Top-centre notices at each AOS and LOS the Sim Clock crosses while the page is open, and at
 * each change of Prime station.
 */
export function PassNotices({
  answer,
  nowMs,
  stations,
  primeNotice,
  greying,
  children,
}: PassNoticesProps) {
  const notices = usePassNotices(answer, nowMs, stations, primeNotice, greying);
  return (
    <div className="pass-notices" role="status" aria-live="polite">
      {children}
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
