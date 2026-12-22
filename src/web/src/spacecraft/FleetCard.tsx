import type { ActiveAlarms } from "../alarms/useAlarms";
import { SpacecraftName } from "../mission/SpacecraftName";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { useScenarioRun } from "../mission/useScenarioRun";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { alarmsText, modeTone, useFleetStatus } from "./fleetStatus";
import "./FleetCard.css";

/** S8's Fleet card: a line for each spacecraft that isn't active, which makes it active. */
export function FleetCard({
  alarms,
  stations,
  nowMs,
}: {
  alarms: ActiveAlarms;
  stations: readonly GroundStation[];
  nowMs: number;
}) {
  const fleet = useFleet();
  const active = useMissionAddresses().spacecraft.noradId;
  const inScenario = useScenarioRun() !== null;
  const others = flyingOf(fleet).filter((each) => each.noradId !== active);
  const statuses = useFleetStatus(others, alarms, stations, nowMs, !inScenario);
  if (inScenario || others.length === 0) return null;
  return (
    <section className="surface card fleet-card" aria-labelledby="fleet-card-title">
      <div className="card-head">
        <h3 id="fleet-card-title">Rest of the fleet</h3>
      </div>
      <ul>
        {others.map((each) => {
          const status = statuses.get(each.noradId);
          return (
            <li key={each.noradId}>
              <button
                type="button"
                className="fleet-line"
                onClick={() => fleet.activate(each.noradId)}
              >
                <span>
                  <span className="visually-hidden">Work with </span>
                  <SpacecraftName spacecraft={each} />
                </span>
                <span className={`chip ${modeTone(status?.mode)}`}>
                  {status?.mode ?? "NO TELEMETRY YET"}
                </span>
                <span className="fleet-facts">
                  <span className="mono">{status?.nextPass}</span>
                  {status?.battery && (
                    <span>
                      Battery <span className="mono">{status.battery}</span>
                    </span>
                  )}
                </span>
                <span className="fleet-alarms">{alarmsText(status?.alarms ?? null)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
