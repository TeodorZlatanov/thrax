import { useEffect } from "react";

import { formatPassTime } from "../passes/passTimes";

type PreviewNoticeProps = {
  /** The moment the globe shows, in ms since the epoch. */
  shownMs: number;
  /** The Sim Clock now, in ms since the epoch. */
  nowMs: number;
  onBackToLive: () => void;
};

/** Says that the globe shows a later time than now, and which. The button or Esc returns to now. */
export function PreviewNotice({ shownMs, nowMs, onBackToLive }: PreviewNoticeProps) {
  useEffect(() => {
    const backToLiveOnEscape = (event: KeyboardEvent) => {
      // An open station card takes Esc first.
      if (event.key === "Escape" && !event.defaultPrevented) onBackToLive();
    };
    document.addEventListener("keydown", backToLiveOnEscape);
    return () => document.removeEventListener("keydown", backToLiveOnEscape);
  }, [onBackToLive]);

  return (
    <div className="surface preview-notice">
      <span>
        <span className="preview-notice-label">Previewing</span>{" "}
        <span className="mono">{formatPassTime(new Date(shownMs).toISOString(), nowMs)}</span> UTC
      </span>
      <button type="button" className="button small" onClick={onBackToLive}>
        Back to live
      </button>
    </div>
  );
}
