import { useId, useState } from "react";

import { Select } from "../controls/Select";
import { Who } from "../names/Who";
import { isLost, usePoll } from "../polling/usePoll";
import {
  DEBRIEFS_URL,
  debriefUrl,
  type Opens,
  parseDebrief,
  parseDebriefRuns,
  signDebrief,
} from "./debriefsApi";
import {
  compareHeads,
  compareRows,
  dayMinute,
  duration,
  faultLine,
  rowTime,
  runLine,
  scenarioChoices,
} from "./debriefsView";
import "./Debriefs.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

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

type ReflectionFormProps = { runId: number; onSigned: () => void };

/** The two questions and Sign debrief; both must be answered, and it can't be undone. */
function ReflectionForm({ runId, onSigned }: ReflectionFormProps) {
  const wellId = useId();
  const differentlyId = useId();
  const whyId = useId();
  const [wentWell, setWentWell] = useState("");
  const [doDifferently, setDoDifferently] = useState("");
  const [signing, setSigning] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const missing = wentWell.trim() === "" || doDifferently.trim() === "";
  return (
    <form
      className="reflection"
      onSubmit={(event) => {
        event.preventDefault();
        if (missing) return;
        setSigning(true);
        setProblem(null);
        signDebrief(runId, wentWell.trim(), doDifferently.trim())
          .then(onSigned)
          .catch((error: unknown) => setProblem((error as Error).message))
          .finally(() => setSigning(false));
      }}
    >
      <OnlyFor role="operator">
        <label className="field-label" htmlFor={wellId}>
          What went well
        </label>
        <textarea
          id={wellId}
          className="field-input"
          value={wentWell}
          onChange={(event) => setWentWell(event.target.value)}
        />
        <label className="field-label" htmlFor={differentlyId}>
          What I would do differently
        </label>
        <textarea
          id={differentlyId}
          className="field-input"
          value={doDifferently}
          onChange={(event) => setDoDifferently(event.target.value)}
        />
        <div className="form-buttons">
          <button
            type="submit"
            className="button primary"
            disabled={missing || signing}
            aria-describedby={missing ? whyId : undefined}
          >
            Sign debrief
          </button>
          <span id={whyId} className="muted">
            {missing ? "Answer both first" : "A signed debrief can't be changed"}
          </span>
        </div>
        {problem && (
          <p className="field-problem" role="alert">
            {problem}
          </p>
        )}
      </OnlyFor>
      <RoleReason role="operator" />
    </form>
  );
}

type DebriefCardProps = { runId: number; onOpen: (runId: number, opens: Opens) => void };

/** One run's debrief: its Faults with their measured times, and its timeline. */
function DebriefCard({ runId, onOpen }: DebriefCardProps) {
  const [changes, setChanges] = useState(0);
  const poll = usePoll(debriefUrl(runId), DEBRIEF_POLL_MS, parseDebrief, {
    refreshKey: String(changes),
  });
  const debrief = poll.latest;
  if (debrief === null) {
    return (
      <section className="surface card debrief-card" aria-label="Debrief">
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
    <section className="surface card debrief-card" aria-labelledby="debrief-title">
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
                    <div key={key} className="surface tile">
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
              <button type="button" onClick={() => row.opens && onOpen(run.id, row.opens)}>
                {row.text}
              </button>
            ) : (
              <span>{row.text}</span>
            )}
            <Who by={row.by} />
          </li>
        ))}
      </ol>
      {debrief.comparison.length > 0 && (
        <>
          <h3 className="debrief-subhead">Compare</h3>
          <div className="compare-scroll">
            <table className="compare">
              <thead>
                <tr>
                  <th scope="col">Attempt</th>
                  {compareHeads(debrief.comparison).map((head, place) => (
                    <th key={place} scope="colgroup" colSpan={3}>
                      {head}
                    </th>
                  ))}
                </tr>
                <tr>
                  <th />
                  {compareHeads(debrief.comparison).flatMap((_, place) =>
                    ["To detect", "To diagnose", "To recover"].map((label) => (
                      <th key={`${place}-${label}`} scope="col" className="muted">
                        {label}
                      </th>
                    )),
                  )}
                </tr>
              </thead>
              <tbody>
                {compareRows(debrief.comparison).map((row) => (
                  <tr key={row.attempt}>
                    <th scope="row">{row.attempt}</th>
                    {row.cells.map((cell, index) => (
                      <td key={index} className="mono">
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <h3 className="debrief-subhead">Reflection</h3>
      {debrief.reflection ? (
        <dl className="reflection-signed">
          <dt>What went well</dt>
          <dd>{debrief.reflection.went_well}</dd>
          <dt>What I would do differently</dt>
          <dd>{debrief.reflection.do_differently}</dd>
          <dd className="muted">
            Signed {dayMinute(debrief.reflection.signed_at)}
            <Who by={debrief.reflection.by} prefix=" by " />
          </dd>
        </dl>
      ) : (
        <ReflectionForm runId={run.id} onSigned={() => setChanges((count) => count + 1)} />
      )}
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
          className={`surface card debrief-runs${isLost(runs) ? " greyed" : ""}`}
          aria-labelledby="runs-title"
        >
          <div className="card-head">
            <h3 id="runs-title">Runs</h3>
            {all.length > 0 && (
              <Select
                label="Scenario"
                labelDisplay="hidden"
                value={scenario}
                options={[
                  { value: "", label: "Every Scenario" },
                  ...scenarioChoices(all).map((each) => ({ value: each.id, label: each.title })),
                ]}
                onChange={setScenario}
              />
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
