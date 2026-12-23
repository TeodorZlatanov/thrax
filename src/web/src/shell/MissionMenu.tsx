import { useCallback, useEffect, useId, useRef, useState } from "react";

import { alarmCount } from "../alarms/alarmsView";
import { type ActiveAlarms, alarmsOf } from "../alarms/useAlarms";
import { useDismissal } from "../controls/useDismissal";
import { SPACECRAFT_COLOURS } from "../mission/fleetApi";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { useScenarioRun } from "../mission/useScenarioRun";
import { useModes } from "../spacecraft/fleetStatus";
import "./MissionMenu.css";
import { ROLE_NAMES } from "../session/roles";
import { useSession } from "../session/useSession";

type MissionMenuProps = {
  /** The whole fleet's active alarms, for each spacecraft's count. */
  alarms: ActiveAlarms;
  /** The Active spacecraft has just changed, so the selector takes the focus back. */
  justSwitched: boolean;
  /** Opens S17. */
  onManage: () => void;
  /** Opens the Instructor screen, S13. */
  onInstructor: () => void;
};

/**
 * The top bar's spacecraft selector: which spacecraft is active, and changing it. It is also the
 * mission menu, with the way to the Instructor screen, which the rail doesn't lead to.
 */
export function MissionMenu({ alarms, justSwitched, onManage, onInstructor }: MissionMenuProps) {
  const fleet = useFleet();
  const { spacecraft: active } = useMissionAddresses();
  const run = useScenarioRun();
  const { account } = useSession();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  const modes = useModes(flyingOf(fleet), open && run === null);

  // A switch replaces every screen, and the focus would otherwise fall back to the page's top.
  useEffect(() => {
    if (justSwitched) button.current?.focus();
  }, [justSwitched]);

  const close = useCallback(() => setOpen(false), []);
  useDismissal(open, close, root, button);

  return (
    <div className="mission-and-role">
      <div className="mission-menu" ref={root}>
        <button
          ref={button}
          type="button"
          className="surface spacecraft"
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen((was) => !was)}
        >
          <b>
            <span
              className="spacecraft-dot"
              style={{ background: SPACECRAFT_COLOURS[active.colour] }}
              aria-hidden="true"
            />
            {active.name}
          </b>
          <small>
            {active.model} · NORAD {active.noradId} (shadowed)
          </small>
        </button>
        {open && (
          <div id={menuId} className="mission-menu-panel">
            {run ? (
              <div className="mission-menu-row current scenario" aria-current="true">
                <span className="scenario-dot" aria-hidden="true" />
                {run.scenario.title} v{run.scenario_version}
              </div>
            ) : (
              <>
                <div className="mission-menu-row current" aria-current="true">
                  <span className="live-dot" aria-hidden="true" />
                  Live Mission
                </div>
                <div role="group" aria-label="Active spacecraft">
                  {flyingOf(fleet).map((each) => {
                    const own = alarmsOf(alarms, each.mission);
                    const count = own && alarmCount(own);
                    const mode = modes.get(each.noradId);
                    const chosen = each.noradId === active.noradId;
                    return (
                      <button
                        key={each.noradId}
                        type="button"
                        className={`mission-menu-row spacecraft-row${chosen ? " chosen" : ""}`}
                        aria-pressed={chosen}
                        onClick={() => {
                          setOpen(false);
                          if (!chosen) fleet.activate(each.noradId);
                        }}
                      >
                        <span
                          className="spacecraft-dot"
                          style={{ background: SPACECRAFT_COLOURS[each.colour] }}
                          aria-hidden="true"
                        />
                        {each.name}
                        <span className="muted">
                          {each.model}
                          {mode && mode !== "SAFE" && ` · ${mode}`}
                        </span>
                        {mode === "SAFE" && <span className="chip warning">SAFE</span>}
                        {own === null && (
                          <span className="muted alarms-unknown">Alarms not known</span>
                        )}
                        {count && (
                          <span className={`chip ${count.tone}`}>
                            {count.count} {count.count === 1 ? "alarm" : "alarms"}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  className="mission-menu-row manage"
                  onClick={() => {
                    setOpen(false);
                    onManage();
                  }}
                >
                  Manage spacecraft
                </button>
              </>
            )}
            {run && <p className="mission-menu-note">Scenario: BALKAN-2-SIM only</p>}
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
      {/* An Operator's is the everyday role, so it goes without saying. */}
      {account && account.actingAs !== "operator" && (
        <span className="chip role-chip">{ROLE_NAMES[account.actingAs].toUpperCase()}</span>
      )}
    </div>
  );
}
