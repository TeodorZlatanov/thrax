import type { PassStatus } from "./passStatus";
import "./PassStatusPill.css";

/** The element the pill moves focus to: the panel's pass card, or the panel when it has none. */
export const PASS_CARD_ID = "pass-panel-card";
export const PASS_PANEL_ID = "pass-panel";

function showPassCard() {
  const target = document.getElementById(PASS_CARD_ID) ?? document.getElementById(PASS_PANEL_ID);
  target?.scrollIntoView({ block: "nearest" });
  target?.focus();
}

function PillIcon({ tone }: { tone: PassStatus["tone"] }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {tone === "nominal" ? (
        <path d="m5 12.5 4.5 4.5L19 7.5" />
      ) : (
        <>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 7v5l3 2" />
        </>
      )}
    </svg>
  );
}

/**
 * The pass status pill in the top bar: the pass in progress, or the next one. It is a button
 * that takes the Operator to the pass card; its text isn't a live region, so a screen reader
 * isn't read a countdown every second.
 */
export function PassStatusPill({ status }: { status: PassStatus }) {
  return (
    <button type="button" className={`pass-pill ${status.tone}`} onClick={showPassCard}>
      <PillIcon tone={status.tone} />
      <span>{status.lead}</span>
      {status.detail && (
        <>
          <span className="pass-pill-separator" aria-hidden="true" />
          <span className="pass-pill-detail">{status.detail}</span>
        </>
      )}
    </button>
  );
}
