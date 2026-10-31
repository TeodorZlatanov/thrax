import { alarmCount } from "../alarms/alarmsView";
import { useAlarms } from "../alarms/useAlarms";
import { heldText, speedText } from "../clock/formatSimClock";
import type { SimClockDisplay } from "../clock/useSimClock";
import type { ScenarioRun } from "../instructor/instructorApi";
import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { MissionAddressesProvider } from "../mission/MissionAddressesProvider";
import "./ScenarioBanner.css";

/** The Live Mission's unacknowledged alarms, counted while a run has the screens; hidden at zero. */
function LiveAlarmCount() {
  const live = useAlarms();
  const count = live.alarms && alarmCount(live.alarms);
  if (!count) return null;
  const label = `${count.count} unacknowledged Live Mission ${count.count === 1 ? "alarm" : "alarms"}`;
  return (
    <span className={`live-alarm-count ${count.tone}`} title={label} aria-label={label}>
      Live <span className="mono">{count.count}</span>
    </span>
  );
}

type ScenarioBannerProps = { run: ScenarioRun; clock: SimClockDisplay };

/** The strip across the top while a run is active: which Scenario, its speed, and the Live alarms. */
export function ScenarioBanner({ run, clock }: ScenarioBannerProps) {
  const reading = clock.status === "connecting" ? null : clock.reading;
  const speed = reading && speedText(reading);
  const held = reading && heldText(reading);
  return (
    <div className="scenario-banner" role="region" aria-label="Scenario">
      <span className="scenario-banner-label">Scenario</span>
      <b>
        {run.scenario.title} v{run.scenario_version}
      </b>
      {speed && <span className="mono">{speed}</span>}
      {held && <span className="muted">{held}</span>}
      <span className="scenario-banner-end">
        <MissionAddressesProvider addresses={LIVE_ADDRESSES}>
          <LiveAlarmCount />
        </MissionAddressesProvider>
      </span>
    </div>
  );
}
