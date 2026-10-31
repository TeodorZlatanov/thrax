import { isLost, usePoll } from "../polling/usePoll";
import { parseScenarios, SCENARIOS_URL } from "./instructorApi";
import { scenarioLine } from "./instructorView";
import "./Instructor.css";

const SCENARIOS_POLL_MS = 10_000;

/** The Instructor screen (S13): the Scenarios, each with what it is and how long it runs. */
export function Instructor() {
  const scenarios = usePoll(SCENARIOS_URL, SCENARIOS_POLL_MS, parseScenarios);
  const lost = isLost(scenarios);
  return (
    <section className="screen instructor" aria-labelledby="instructor-title">
      <header className="screen-head">
        <div>
          <h1 id="instructor-title">Instructor</h1>
          <p className="screen-line">No Scenario running</p>
        </div>
      </header>
      <div className="instructor-layout">
        <section
          className={`glass card instructor-card${lost ? " greyed" : ""}`}
          aria-labelledby="scenario-list-title"
        >
          <div className="card-head">
            <h3 id="scenario-list-title">Scenarios</h3>
          </div>
          {scenarios.latest === null ? (
            lost ? (
              <p className="muted" role="status">
                The ops service isn&apos;t responding. Retrying.
              </p>
            ) : (
              <div className="instructor-skeleton" aria-busy="true">
                {[0, 1, 2].map((row) => (
                  <span key={row} className="skeleton" />
                ))}
              </div>
            )
          ) : scenarios.latest.length === 0 ? (
            <p className="empty-state">
              No Scenarios yet. Add a YAML file to operations/scenarios/ and restart ops.
            </p>
          ) : (
            <ul className="scenario-rows">
              {scenarios.latest.map((scenario) => (
                <li key={scenario.id} className="scenario-row">
                  <div className="scenario-name">
                    <b>{scenario.title}</b>
                    {scenario.version !== null && (
                      <span className="mono muted"> v{scenario.version}</span>
                    )}
                    {scenario.purpose && <p className="muted">{scenario.purpose}</p>}
                    <p className="muted scenario-facts">{scenarioLine(scenario)}</p>
                    {scenario.problem !== null && (
                      <p className="scenario-problem">Can&apos;t be run: {scenario.problem}</p>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {lost && scenarios.latest !== null && (
            <p className="muted" role="status">
              The ops service isn&apos;t responding. Retrying.
            </p>
          )}
        </section>
      </div>
    </section>
  );
}
