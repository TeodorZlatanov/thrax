import { useEffect, useId, useRef, useState } from "react";

import { useScenarioRun } from "../mission/useScenarioRun";
import "./MissionMenu.css";

type MissionMenuProps = {
  /** Opens the Instructor screen, S13. */
  onInstructor: () => void;
};

/**
 * The top bar's spacecraft selector, which opens the mission menu: the mission on screen, and
 * the way to the Instructor screen, which the rail doesn't lead to.
 */
export function MissionMenu({ onInstructor }: MissionMenuProps) {
  const run = useScenarioRun();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return undefined;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    const closeOutside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", closeOnEscape);
    document.addEventListener("pointerdown", closeOutside);
    return () => {
      document.removeEventListener("keydown", closeOnEscape);
      document.removeEventListener("pointerdown", closeOutside);
    };
  }, [open]);

  return (
    <div className="mission-menu" ref={root}>
      <button
        ref={button}
        type="button"
        className="glass spacecraft"
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => setOpen((was) => !was)}
      >
        <b>BALKAN-2-SIM</b>
        <small>6U · NORAD 69024 (shadowed)</small>
      </button>
      {open && (
        <div id={menuId} className="mission-menu-panel">
          {run ? (
            <div className="mission-menu-row current scenario" aria-current="true">
              <span className="scenario-dot" aria-hidden="true" />
              {run.scenario.title} v{run.scenario_version}
            </div>
          ) : (
            <div className="mission-menu-row current" aria-current="true">
              <span className="live-dot" aria-hidden="true" />
              Live Mission
            </div>
          )}
          <hr />
          <button
            type="button"
            className="mission-menu-row"
            onClick={() => {
              setOpen(false);
              onInstructor();
            }}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d="M2 3h20" />
              <path d="M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3" />
              <path d="m7 21 5-5 5 5" />
            </svg>
            Instructor
          </button>
        </div>
      )}
    </div>
  );
}
