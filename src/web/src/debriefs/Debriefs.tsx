import { useId, useState } from "react";

import { isLost, usePoll } from "../polling/usePoll";
import {
  DEBRIEFS_URL,
  debriefUrl,
  type Opens,
  parseDebrief,
  parseDebriefRuns,
} from "./debriefsApi";
import { duration, faultLine, rowTime, runLine, scenarioChoices } from "./debriefsView";
import "./Debriefs.css";

const RUNS_POLL_MS = 10_000;
const DEBRIEF_POLL_MS = 10_000;

/** Lucide graduation-cap, for the rail. */
export function GraduationCapIcon() {
  return (
    <>
      <path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z" />
      <path d="M22 10v6" />
      <path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5" />
    </>
  );
}

function Skeleton({ rows }: { rows: number }) {
  return (
    <div className="debriefs-skeleton" aria-busy="true">
      {Array.from({ length: rows }, (_, row) => (
        <span key={row} className="skeleton" />
      ))}
    </div>
  );
}

const TILES = [
  ["To detect", "detect_after_s"],
  ["To diagnose", "diagnose_after_s"],
  ["To recover", "recover_after_s"],
] as const;

/** Lucide flag, for the truth's rows. */
function FlagIcon() {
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
      <path d="M4 22V4a1 1 0 0 1 .4-.8A6 6 0 0 1 8 2c3 0 5 2 7.333 2q2 0 3.067-.8A1 1 0 0 1 20 4v10a1 1 0 0 1-.4.8A6 6 0 0 1 16 16c-3 0-5-2-8-2a6 6 0 0 0-4 1.528" />
    </svg>
  );
}

type DebriefCardProps = { runId: number; onOpen: (runId: number, opens: Opens) => void };

/** One run's debrief: its Faults with their measured times, and its timeline. */
function DebriefCard({ runId, onOpen }: DebriefCardProps) {
  const poll = usePoll(debriefUrl(runId), DEBRIEF_POLL_MS, parseDebrief);
  const debrief = poll.latest;
  if (debrief === null) {
    return (
      <section className="glass card debrief-card" aria-label="Debrief">
        {isLost(poll) ? (
          <p className="muted" role="status">
            The ops service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={4} />
        )}
      </section>
    );
  }
  const { run, faults } = debrief;
  return (
    <section className="glass card debrief-card" aria-labelledby="debrief-title">
      <div className="card-head">
        <h3 id="debrief-title">
          {run.title} <span className="mono muted">v{run.version}</span>
        </h3>
      </div>
      <p className="muted debrief-line">{runLine(run)}</p>
      {faults.length === 0 ? (
        <p className="empty-state">No Fault in this run.</p>
      ) : (
        <ul className="debrief-faults">
          {faults.map((fault) => (
            <li key={fault.id}>
              <p>
                {faultLine(fault)}
                {fault.known_in_advance && <span className="chip known">KNOWN IN ADVANCE</span>}
              </p>
              {fault.came && (
                <div className="debrief-tiles">
                  {TILES.map(([label, key]) => (
                    <div key={key} className="glass tile">
                      <span className="tile-label">{label}</span>
                      <span className={fault[key] === null ? "tile-none" : "tile-time mono"}>
                        {duration(fault[key])}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <h3 className="debrief-subhead">Timeline</h3>
      <ol className="debrief-timeline">
        {debrief.timeline.map((row, index) => (
          <li key={index} className={row.side}>
            <span className="mono muted">{rowTime(row.at, run.clock_start)}</span>
            {row.side === "truth" && <FlagIcon />}
            {row.opens ? (
              <button
                type="button"
                className="link-button"
                onClick={() => row.opens && onOpen(run.id, row.opens)}
              >
                {row.text}
              </button>
            ) : (
              <span>{row.text}</span>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

/** The Debriefs screen (S14): every Scenario run, and the debrief of the one chosen. */
export function Debriefs({
  initialRunId,
  onOpen,
}: {
  initialRunId: number | null;
  /** Open a timeline row's record, in the run's own records. */
  onOpen: (runId: number, opens: Opens) => void;
}) {
  const filterId = useId();
  const runs = usePoll(DEBRIEFS_URL, RUNS_POLL_MS, parseDebriefRuns);
  const [scenario, setScenario] = useState("");
  const [chosen, setChosen] = useState<number | null>(initialRunId);
  const all = runs.latest ?? [];
  const shown = scenario === "" ? all : all.filter((run) => run.scenario_id === scenario);
  const ended = all.filter((run) => run.ended_at !== null);
  const selected = chosen ?? ended[0]?.id ?? null;
  return (
    <section className="screen debriefs" aria-labelledby="debriefs-title">
      <header className="screen-head">
        <div>
          <h1 id="debriefs-title">Debriefs</h1>
          <p className="screen-line">
            Each Scenario run's truth beside what you did, and your reflection
          </p>
        </div>
      </header>
      <div className="debriefs-layout">
        <section
          className={`glass card debrief-runs${isLost(runs) ? " greyed" : ""}`}
          aria-labelledby="runs-title"
        >
          <div className="card-head">
            <h3 id="runs-title">Runs</h3>
            {all.length > 0 && (
              <>
                <label className="visually-hidden" htmlFor={filterId}>
                  Scenario
                </label>
                <select
                  id={filterId}
                  className="field-input"
                  value={scenario}
                  onChange={(event) => setScenario(event.target.value)}
                >
                  <option value="">Every Scenario</option>
                  {scenarioChoices(all).map((each) => (
                    <option key={each.id} value={each.id}>
                      {each.title}
                    </option>
                  ))}
                </select>
              </>
            )}
          </div>
          {runs.latest === null ? (
            isLost(runs) ? (
              <p className="muted" role="status">
                The ops service isn&apos;t responding. Retrying.
              </p>
            ) : (
              <Skeleton rows={3} />
            )
          ) : shown.length === 0 ? (
            <p className="empty-state">No runs yet. Start a Scenario from the Instructor screen.</p>
          ) : (
            <ul className="debrief-run-rows">
              {shown.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className={run.id === selected ? "debrief-run selected" : "debrief-run"}
                    aria-current={run.id === selected ? "true" : undefined}
                    disabled={run.ended_at === null}
                    onClick={() => setChosen(run.id)}
                  >
                    <b>
                      {run.title} <span className="mono muted">v{run.version}</span>
                    </b>
                    <span className="muted">{runLine(run)}</span>
                    <span className={run.signed ? "chip signed" : "chip unsigned"}>
                      {run.signed ? "Signed" : "Not signed"}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
        {selected !== null && <DebriefCard key={selected} runId={selected} onOpen={onOpen} />}
      </div>
    </section>
  );
}
