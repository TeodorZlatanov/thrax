import { useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { scenarioAddresses } from "../mission/missionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import {
  ACTIVE_RUN_URL,
  type ClockSetting,
  endScenarioRun,
  type ListedScenario,
  LIVE_START_URL,
  NEWEST_RUN_URL,
  parseLiveStart,
  parseRunOrNone,
  parseScenarioClock,
  parseScenarios,
  SCENARIOS_URL,
  type ScenarioRun,
  type ScenarioClockReading,
  setScenarioClock,
  startScenarioRun,
} from "./instructorApi";
import { endedLine, liveValueLine, minuteText, scenarioLine, timeLeftText } from "./instructorView";
import { FaultsCard } from "./FaultsCard";
import "./Instructor.css";

const SCENARIOS_POLL_MS = 10_000;
const RUN_POLL_MS = 2_000;
const CLOCK_POLL_MS = 1_000;

/** "2026-10-29 23:41:07", a Scenario time to the second. */
const secondText = (iso: string) => new Date(iso).toISOString().slice(0, 19).replace("T", " ");

const SPEEDS = [1, 10, 60] as const;

type ClockControlProps = {
  clock: ScenarioClockReading;
  disabled: boolean;
  onProblem: (problem: string | null) => void;
};

/** Pause, 1x, 10x and 60x: the chosen one filled, outlined instead while a Pass holds it at 1x. */
function ClockControl({ clock, disabled, onProblem }: ClockControlProps) {
  const [sending, setSending] = useState(false);
  const speed = SPEEDS.find((each) => each === clock.speed) ?? 1;
  const set = (setting: ClockSetting) => {
    setSending(true);
    onProblem(null);
    setScenarioClock(setting)
      .catch((error: unknown) => onProblem((error as Error).message))
      .finally(() => setSending(false));
  };
  return (
    <div className="clock-control" role="group" aria-label="Scenario clock">
      <button
        type="button"
        className={clock.paused ? "button primary" : "button"}
        aria-pressed={clock.paused}
        disabled={disabled || sending}
        onClick={() => set({ speed, paused: !clock.paused })}
      >
        {clock.paused ? "Resume" : "Pause"}
      </button>
      {SPEEDS.map((each) => {
        const chosen = !clock.paused && clock.speed === each;
        return (
          <button
            key={each}
            type="button"
            className={chosen ? (clock.held ? "button held" : "button primary") : "button"}
            aria-pressed={chosen}
            disabled={disabled || sending}
            onClick={() => set({ speed: each, paused: false })}
          >
            {each}×
          </button>
        );
      })}
    </div>
  );
}

type RunCardProps = { run: ScenarioRun; lost: boolean; onEnded: (run: ScenarioRun) => void };

/** The run in progress: its Scenario clock, the time left, and End run. */
function RunCard({ run, lost, onEnded }: RunCardProps) {
  const clockPoll = usePoll(
    `${scenarioAddresses(run.id).sim}/clock`,
    CLOCK_POLL_MS,
    parseScenarioClock,
  );
  const clock = clockPoll.latest?.clock ?? null;
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <section
      className={`surface card instructor-card run-card${lost ? " greyed" : ""}`}
      aria-labelledby="run-card-title"
    >
      <div className="card-head">
        <h3 id="run-card-title">
          {run.scenario.title} <span className="mono muted">v{run.scenario_version}</span>
        </h3>
      </div>
      {clock === null ? (
        <div className="instructor-skeleton" aria-busy="true">
          <span className="skeleton" />
        </div>
      ) : (
        <>
          <p className="scenario-clock mono">
            {secondText(clock.utc)} <span className="muted">UTC · DOY {clock.day_of_year}</span>
          </p>
          <ClockControl clock={clock} disabled={lost} onProblem={setProblem} />
          <p className="muted">
            {clock.held && `1× during the Pass, ${clock.speed}× after LOS · `}
            {timeLeftText(run, Date.parse(clock.utc))}
          </p>
        </>
      )}
      <div className="form-buttons">
        <button
          type="button"
          className="button"
          disabled={lost}
          onClick={() => {
            setProblem(null);
            setConfirming(true);
          }}
        >
          End run
        </button>
      </div>
      {lost && (
        <p className="muted" role="status">
          The ops service isn&apos;t responding. Retrying. The run keeps going in its Simulator.
        </p>
      )}
      {problem && (
        <p className="instructor-problem" role="alert">
          {problem}
        </p>
      )}
      {confirming && (
        <ConfirmDialog
          title={`End ${run.scenario.title}?`}
          confirm="End run"
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            setConfirming(false);
            endScenarioRun()
              .then(onEnded)
              .catch((error: unknown) => setProblem((error as Error).message));
          }}
        >
          The run stops where it is, and every screen goes back to the Live Mission. It can&apos;t
          be resumed.
        </ConfirmDialog>
      )}
    </section>
  );
}

type ScenarioListProps = {
  scenarios: readonly ListedScenario[] | null;
  lost: boolean;
  onStarted: (run: ScenarioRun) => void;
};

/** Every Scenario, each runnable one with Start and the choice of where it starts. */
function ScenarioList({ scenarios, lost, onStarted }: ScenarioListProps) {
  const [choosing, setChoosing] = useState<string | null>(null);
  const [startFrom, setStartFrom] = useState<"file" | "live">("file");
  const live = usePoll(choosing === null ? null : LIVE_START_URL, 10_000, parseLiveStart);
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <section
      className={`surface card instructor-card${lost ? " greyed" : ""}`}
      aria-labelledby="scenario-list-title"
    >
      <div className="card-head">
        <h3 id="scenario-list-title">Scenarios</h3>
      </div>
      {scenarios === null ? (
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
      ) : scenarios.length === 0 ? (
        <p className="empty-state">
          No Scenarios yet. Add a YAML file to operations/scenarios/ and restart ops.
        </p>
      ) : (
        <ul className="scenario-rows">
          {scenarios.map((scenario) => (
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
                {choosing === scenario.id && (
                  <form
                    className="scenario-start"
                    onSubmit={(event) => {
                      event.preventDefault();
                      setStarting(true);
                      setProblem(null);
                      startScenarioRun(scenario.id, startFrom)
                        .then((run) => {
                          setChoosing(null);
                          onStarted(run);
                        })
                        .catch((error: unknown) => setProblem((error as Error).message))
                        .finally(() => setStarting(false));
                    }}
                  >
                    <fieldset>
                      <legend className="field-label">Start from</legend>
                      <label>
                        <input
                          type="radio"
                          name="start-from"
                          value="file"
                          checked={startFrom === "file"}
                          onChange={() => setStartFrom("file")}
                        />{" "}
                        The Scenario&apos;s start
                        {scenario.starts_at && (
                          <span className="muted"> · {minuteText(scenario.starts_at)}</span>
                        )}
                      </label>
                      <label>
                        <input
                          type="radio"
                          name="start-from"
                          value="live"
                          checked={startFrom === "live"}
                          onChange={() => setStartFrom("live")}
                        />{" "}
                        The Live Mission&apos;s state
                      </label>
                      {startFrom === "live" &&
                        (live.latest === null ? (
                          <p className="muted">Reading the Live Mission&apos;s newest values</p>
                        ) : (
                          <ul className="live-values muted">
                            {live.latest.values.map((value) => (
                              <li key={value.parameter}>{liveValueLine(value)}</li>
                            ))}
                            {live.latest.problem && (
                              <li className="scenario-problem">
                                Can&apos;t start from it: {live.latest.problem}
                              </li>
                            )}
                          </ul>
                        ))}
                    </fieldset>
                    <div className="form-buttons">
                      <button
                        type="submit"
                        className="button primary"
                        disabled={
                          starting ||
                          (startFrom === "live" &&
                            (live.latest === null || live.latest.problem !== null))
                        }
                      >
                        {starting ? "Starting" : "Start run"}
                      </button>
                      <button type="button" className="button" onClick={() => setChoosing(null)}>
                        Cancel
                      </button>
                    </div>
                  </form>
                )}
              </div>
              {scenario.problem === null && choosing !== scenario.id && (
                <button
                  type="button"
                  className="button small"
                  disabled={lost}
                  onClick={() => {
                    setProblem(null);
                    setStartFrom("file");
                    setChoosing(scenario.id);
                  }}
                >
                  Start
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {problem && (
        <p className="instructor-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}

/** The Instructor screen (S13): the Scenarios between runs, and the run card during one. */
export function Instructor({ onEnded }: { onEnded: (runId: number) => void }) {
  const scenarios = usePoll(SCENARIOS_URL, SCENARIOS_POLL_MS, parseScenarios);
  const active = usePoll(ACTIVE_RUN_URL, RUN_POLL_MS, parseRunOrNone);
  const newest = usePoll(NEWEST_RUN_URL, RUN_POLL_MS, parseRunOrNone);
  // What this screen just did, shown until the polls catch up with it.
  const [justNow, setJustNow] = useState<ScenarioRun | null>(null);
  const lost = isLost(active);
  const polledRun = active.latest?.run ?? null;
  const run =
    justNow && justNow.ended_at === null && (polledRun === null || polledRun.id === justNow.id)
      ? justNow
      : polledRun;
  const runClock = usePoll(
    run ? `${scenarioAddresses(run.id).sim}/clock` : null,
    CLOCK_POLL_MS,
    parseScenarioClock,
  );
  const scenarioUtc = runClock.latest?.clock?.utc;
  const scenarioNowMs = scenarioUtc ? Date.parse(scenarioUtc) : null;
  const lastEnded = justNow?.ended_at ? justNow : (newest.latest?.run ?? null);
  const ended = run === null && lastEnded ? endedLine(lastEnded) : null;
  return (
    <section className="screen instructor" aria-labelledby="instructor-title">
      <header className="screen-head">
        <div>
          <h1 id="instructor-title">Instructor</h1>
          <p className="screen-line">
            {run
              ? `Running: ${run.scenario.title} v${run.scenario_version}`
              : active.latest === null
                ? "Reading the runs"
                : "No Scenario running"}
          </p>
        </div>
      </header>
      <div className="instructor-layout">
        {ended && (
          <p className="instructor-ended" role="status">
            {ended}
          </p>
        )}
        {run ? (
          <>
            <RunCard
              key={run.id}
              run={run}
              lost={lost}
              onEnded={(ended) => {
                setJustNow(ended);
                onEnded(ended.id);
              }}
            />
            <FaultsCard key={`faults-${run.id}`} disabled={lost} nowMs={scenarioNowMs} />
          </>
        ) : (
          <ScenarioList
            scenarios={scenarios.latest}
            lost={isLost(scenarios)}
            onStarted={setJustNow}
          />
        )}
      </div>
    </section>
  );
}
