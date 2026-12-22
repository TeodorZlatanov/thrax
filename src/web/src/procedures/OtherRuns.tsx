import { SpacecraftName } from "../mission/SpacecraftName";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { useScenarioRun } from "../mission/useScenarioRun";
import { useActiveRuns } from "./useActiveRuns";

/** The runs waiting on other spacecraft: each goes on while another spacecraft is active. */
export function OtherRuns() {
  const fleet = useFleet();
  const active = useMissionAddresses().spacecraft.noradId;
  const inScenario = useScenarioRun() !== null;
  const others = inScenario ? [] : flyingOf(fleet).filter((each) => each.noradId !== active);
  const waiting = useActiveRuns(others);
  if (waiting.length === 0) return null;
  return (
    <section className="surface card other-runs" aria-labelledby="other-runs-title">
      <div className="card-head">
        <h3 id="other-runs-title">Waiting on other spacecraft</h3>
      </div>
      <ul>
        {waiting.map(({ spacecraft, run }) => (
          <li key={spacecraft.noradId}>
            <SpacecraftName spacecraft={spacecraft} />
            <span>
              {run.title} v{run.version} · step {run.step_records.length} of {run.steps.length}
            </span>
            <button
              type="button"
              className="button small"
              onClick={() => fleet.activate(spacecraft.noradId)}
            >
              Open on {spacecraft.name}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
