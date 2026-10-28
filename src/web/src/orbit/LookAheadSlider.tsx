import { useEffect, useId } from "react";

import { formatLookAhead, LOOK_AHEAD_MAX_MINUTES } from "./lookAhead";

type LookAheadSliderProps = { minutes: number; onChange: (minutes: number) => void };

/**
 * Preview the spacecraft, track and day/night up to 24 hours ahead. The Sim Clock keeps
 * running meanwhile; "Back to live" or Esc returns to now.
 */
export function LookAheadSlider({ minutes, onChange }: LookAheadSliderProps) {
  const sliderId = useId();
  const previewing = minutes > 0;

  useEffect(() => {
    if (!previewing) return;
    const backToLiveOnEscape = (event: KeyboardEvent) => {
      // An open station card takes Esc first.
      if (event.key === "Escape" && !event.defaultPrevented) onChange(0);
    };
    document.addEventListener("keydown", backToLiveOnEscape);
    return () => document.removeEventListener("keydown", backToLiveOnEscape);
  }, [previewing, onChange]);

  const moveByHour = (event: React.KeyboardEvent<HTMLInputElement>) => {
    const step = { PageUp: 60, PageDown: -60 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    onChange(Math.min(LOOK_AHEAD_MAX_MINUTES, Math.max(0, minutes + step)));
  };

  return (
    <div className="look-ahead">
      {previewing && (
        <div className="glass look-ahead-banner">
          <span>
            Previewing <span className="mono">{formatLookAhead(minutes)}</span>
          </span>
          <button type="button" className="button small" onClick={() => onChange(0)}>
            Back to live
          </button>
        </div>
      )}
      <div className="glass look-ahead-control">
        <label htmlFor={sliderId}>Look ahead</label>
        <input
          id={sliderId}
          type="range"
          min={0}
          max={LOOK_AHEAD_MAX_MINUTES}
          step={1}
          value={minutes}
          aria-valuetext={formatLookAhead(minutes)}
          onChange={(event) => onChange(Number(event.target.value))}
          onKeyDown={moveByHour}
        />
        <span className="look-ahead-value mono" aria-hidden="true">
          {formatLookAhead(minutes)}
        </span>
      </div>
    </div>
  );
}
