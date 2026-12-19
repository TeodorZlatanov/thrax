import { type ActiveAlarms, unheardNames } from "./useAlarms";
import { alarmCount } from "./alarmsView";
import "./Alarms.css";

/** Lucide bell. */
function BellIcon() {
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
      <path d="M10.268 21a2 2 0 0 0 3.464 0" />
      <path d="M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326" />
    </svg>
  );
}

/**
 * The top bar's count of unacknowledged alarms: hidden at zero, a dash when Yamcs is silent, and
 * "3+" when one spacecraft's alarms aren't known.
 */
export function AlarmCount({ active, onOpen }: { active: ActiveAlarms; onOpen: () => void }) {
  if (active.lost) {
    return (
      <button
        type="button"
        className="alarm-count unknown"
        title="Alarms unknown: Yamcs isn't responding"
        aria-label="Alarms unknown: Yamcs isn't responding. Open Alarms"
        onClick={onOpen}
      >
        <BellIcon />
        <span className="mono">–</span>
      </button>
    );
  }
  const count = active.alarms && alarmCount(active.alarms);
  const unheard = unheardNames(active);
  if (!count && unheard === null) return null;
  const waiting = count?.count ?? 0;
  const known = `${waiting} unacknowledged ${waiting === 1 ? "alarm" : "alarms"}`;
  const label = unheard === null ? known : `${known}. Not known for ${unheard}`;
  return (
    <button
      type="button"
      className={`alarm-count ${count?.tone ?? "unknown"}`}
      title={label}
      aria-label={`${label}. Open Alarms`}
      onClick={onOpen}
    >
      <BellIcon />
      <span className="mono">{count ? `${waiting}${unheard === null ? "" : "+"}` : "–"}</span>
    </button>
  );
}
