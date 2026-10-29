import type { PassStatus } from "./passStatus";
import "./PassStatusPill.css";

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
 * The pass status pill in the top bar: the pass in progress, or the next one, or that every
 * station is Offline. It is a button
 * that takes the Operator to the pass card; its text isn't a live region, so a screen reader
 * isn't read a countdown every second.
 */
export function PassStatusPill({ status, onShow }: { status: PassStatus; onShow: () => void }) {
  return (
    <button type="button" className={`pass-pill ${status.tone}`} onClick={onShow}>
      {status.tone === "alarm" ? (
        <span className="status-dot alarm" aria-hidden="true" />
      ) : (
        <PillIcon tone={status.tone} />
      )}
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
