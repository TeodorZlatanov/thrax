import { useId, useState } from "react";

import { NotesButton } from "../notes/NotesButton";
import { isLost, usePoll } from "../polling/usePoll";
import {
  abortRun,
  ACTIVE_RUN_URL,
  parseActiveRun,
  parseProcedures,
  PROCEDURES_URL,
  type Run,
  signOffStep,
  skipStep,
  startRun,
} from "./proceduresApi";
import { checkView, headerLine, startProblem, type StepRow, stepRows } from "./proceduresView";
import "./Procedures.css";

// The list only changes when ops restarts with new files; the active run changes as it is worked.
const PROCEDURES_POLL_MS = 30_000;
const ACTIVE_RUN_POLL_MS = 2000;

// A null run is an answer too, so the poll keeps it apart from "no answer yet".
const parseActive = (body: unknown) => ({ run: parseActiveRun(body) });

/** Lucide list-checks: the rail's icon for this screen, and the Logbook's for Procedure entries. */
export function ListChecksIcon() {
  return (
    <>
      <path d="m3 17 2 2 4-4" />
      <path d="m3 7 2 2 4-4" />
      <path d="M13 6h8" />
      <path d="M13 12h8" />
      <path d="M13 18h8" />
    </>
  );
}

type ReasonFormProps = {
  label: string;
  submit: string;
  disabled: boolean;
  onSubmit: (reason: string) => Promise<unknown>;
  onCancel: () => void;
};

/** The reason field that Skip and Abort open; neither happens without one. */
function ReasonForm({ label, submit, disabled, onSubmit, onCancel }: ReasonFormProps) {
  const reasonId = useId();
  const [reason, setReason] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      className="reason-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (reason.trim() === "") return;
        setSending(true);
        setProblem(null);
        onSubmit(reason.trim())
          .catch((error: unknown) => setProblem((error as Error).message))
          .finally(() => setSending(false));
      }}
    >
      <label className="visually-hidden" htmlFor={reasonId}>
        {label}
      </label>
      <input
        id={reasonId}
        className="field-input"
        placeholder={label}
        value={reason}
        maxLength={500}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the form opens because Skip or Abort was clicked
        autoFocus
        onChange={(event) => setReason(event.target.value)}
      />
      <button
        type="submit"
        className="button primary small"
        disabled={disabled || sending || reason.trim() === ""}
      >
        {submit}
      </button>
      <button type="button" className="button small" onClick={onCancel}>
        Cancel
      </button>
      {problem && (
        <p className="step-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

type CurrentStepProps = {
  row: StepRow;
  run: Run;
  lost: boolean;
  onChanged: (run: Run) => void;
};

/** The step waiting for the Operator, in the Accent inner card, with Sign off and Skip. */
function CurrentStep({ row, run, lost, onChanged }: CurrentStepProps) {
  const [skipping, setSkipping] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { step } = row;
  const openedAt = run.step_records.at(-1)?.opened_at ?? run.started_at;
  const check = step.kind === "check" ? checkView(step, run.reading, openedAt) : null;
  const canSignOff = step.kind === "instruction" || check?.kind === "fresh";
  const signOff = (fail = false) => {
    setSending(true);
    setProblem(null);
    signOffStep(run, row.index, fail)
      .then(onChanged)
      .catch((error: unknown) => setProblem((error as Error).message))
      .finally(() => setSending(false));
  };
  return (
    <div className="current-step">
      {step.kind === "instruction" ? (
        <p className="step-text">{row.text}</p>
      ) : (
        <p className="step-text mono">{row.text}</p>
      )}
      {step.note && <p className="step-note muted">{step.note}</p>}
      {check && (
        <p className="check-reading" role="status">
          {check.kind === "waiting" ? (
            <span className="muted">{check.line}</span>
          ) : (
            <>
              <span className="mono">{check.value}</span>
              <span className={`chip ${check.tone}`}>{check.outcome}</span>
              <span className="muted">{check.line}</span>
            </>
          )}
        </p>
      )}
      {skipping ? (
        <ReasonForm
          label="Why skip this step?"
          submit="Skip step"
          disabled={lost}
          onSubmit={(reason) => skipStep(run, row.index, reason).then(onChanged)}
          onCancel={() => setSkipping(false)}
        />
      ) : (
        <div className="step-actions">
          <button
            type="button"
            className="button primary small"
            disabled={lost || sending || !canSignOff}
            onClick={() => signOff()}
          >
            Sign off
          </button>
          {check?.kind === "waiting" && (
            <button
              type="button"
              className="button small"
              disabled={lost || sending}
              onClick={() => signOff(true)}
            >
              Sign off as FAIL
            </button>
          )}
          <button
            type="button"
            className="button small"
            disabled={lost}
            onClick={() => setSkipping(true)}
          >
            Skip
          </button>
        </div>
      )}
      {problem && (
        <p className="step-problem" role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}

/** A done step's outcome, time and what was recorded with it. */
function DoneStep({ row }: { row: StepRow }) {
  return (
    <div className="done-step">
      <p className={row.step.kind === "instruction" ? "step-text" : "step-text mono"}>{row.text}</p>
      <p className="step-record">
        {row.outcome && <span className={`chip ${row.tone}`}>{row.outcome}</span>}
        {row.doneAt && <span className="mono muted">{row.doneAt}</span>}
        {row.value !== null && <span className="mono">{row.value}</span>}
        {row.reason && <span className="muted">{row.reason}</span>}
      </p>
    </div>
  );
}

type RunCardProps = { run: Run; lost: boolean; onChanged: (run: Run) => void };

/** The active run: its steps in order, the current one open, and Abort in the head. */
function RunCard({ run, lost, onChanged }: RunCardProps) {
  const [aborting, setAborting] = useState(false);
  const rows = stepRows(run);
  return (
    <section className={`glass card run-card${lost ? " greyed" : ""}`} aria-labelledby="run-title">
      <div className="card-head">
        <h3 id="run-title">
          {run.title} v{run.version}
        </h3>
        {!aborting && (
          <button
            type="button"
            className="button small abort"
            disabled={lost}
            onClick={() => setAborting(true)}
          >
            Abort
          </button>
        )}
      </div>
      {lost && (
        <p className="run-retrying" role="status">
          The ops service isn&apos;t responding. Retrying.
        </p>
      )}
      {aborting && (
        <ReasonForm
          label="Why abort the run?"
          submit="Abort run"
          disabled={lost}
          onSubmit={(reason) => abortRun(run, reason).then(onChanged)}
          onCancel={() => setAborting(false)}
        />
      )}
      <ol className="run-steps">
        {rows.map((row) => (
          <li
            key={row.index}
            className={`run-step ${row.state}${row.tone ? ` ${row.tone}` : ""}`}
            aria-current={row.state === "current" ? "step" : undefined}
          >
            <span className="step-number" aria-hidden="true">
              {row.number}
            </span>
            <span className="visually-hidden">Step {row.number}</span>
            {row.state === "current" && (
              <CurrentStep row={row} run={run} lost={lost} onChanged={onChanged} />
            )}
            {row.state === "done" && <DoneStep row={row} />}
            {row.state === "later" && <p className="step-text">{row.text}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}

/** S10: the Procedures, the active run worked one step at a time, and the runs before it. */
export function Procedures() {
  const procedures = usePoll(PROCEDURES_URL, PROCEDURES_POLL_MS, parseProcedures);
  const [changes, setChanges] = useState(0);
  const active = usePoll(ACTIVE_RUN_URL, ACTIVE_RUN_POLL_MS, parseActive, {
    refreshKey: String(changes),
  });
  // The run a change answered with, shown until the poll answers again; a changed refreshKey
  // drops any answer already in flight, so the next one is newer than the change.
  const [changed, setChanged] = useState<{ run: Run; before: unknown } | null>(null);
  if (changed && active.latest !== changed.before) setChanged(null);
  const [startError, setStartError] = useState<string | null>(null);
  const lost = isLost(active) || isLost(procedures);
  const run = changed ? changed.run : (active.latest?.run ?? null);
  const activeRun = run?.outcome === "ACTIVE" ? run : null;
  const onChanged = (next: Run) => {
    setChanged({ run: next, before: active.latest });
    setChanges((count) => count + 1);
  };

  return (
    <section className="screen procedures" aria-labelledby="procedures-title">
      <header className="screen-head">
        <div>
          <h1 id="procedures-title">Procedures</h1>
          <p className="screen-line">
            {active.latest ? headerLine(activeRun) : "Reading the runs"}
          </p>
        </div>
        <div className="actions">
          <NotesButton screen="procedures" className="screen-notes-button" />
        </div>
      </header>
      <div className="procedures-layout">
        <section
          className={`glass card procedure-list${lost ? " greyed" : ""}`}
          aria-labelledby="procedure-list-title"
        >
          <div className="card-head">
            <h3 id="procedure-list-title">Procedures</h3>
          </div>
          {procedures.latest === null ? (
            <div className="procedures-skeleton" aria-busy="true">
              {[0, 1, 2, 3].map((row) => (
                <span key={row} className="skeleton" />
              ))}
            </div>
          ) : procedures.latest.length === 0 ? (
            <p className="empty-state">
              No Procedures yet. Add a YAML file to operations/procedures/ and restart ops.
            </p>
          ) : (
            <ul className="procedure-rows">
              {procedures.latest.map((procedure) => {
                const problem = startProblem(procedure, activeRun);
                return (
                  <li key={procedure.id} className="procedure-row">
                    <div className="procedure-name">
                      <b>{procedure.title}</b>
                      {procedure.version !== null && (
                        <span className="mono muted"> v{procedure.version}</span>
                      )}
                      {procedure.purpose && <p className="muted">{procedure.purpose}</p>}
                      {procedure.problem === null ? (
                        <p className="muted procedure-steps">{procedure.steps.length} steps</p>
                      ) : (
                        <p className="procedure-problem">Can&apos;t be run: {procedure.problem}</p>
                      )}
                    </div>
                    {procedure.problem === null && (
                      <button
                        type="button"
                        className="button small"
                        disabled={lost || problem !== null}
                        title={problem ?? undefined}
                        onClick={() => {
                          setStartError(null);
                          startRun(procedure.id)
                            .then(onChanged)
                            .catch((error: unknown) => setStartError((error as Error).message));
                        }}
                      >
                        Start
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {activeRun && (
            <p className="muted procedure-blocked">Finish or abort {activeRun.title} first.</p>
          )}
          {startError && (
            <p className="step-problem" role="alert">
              {startError}
            </p>
          )}
        </section>
        {active.latest === null ? (
          <section className="glass card run-card" aria-busy="true">
            <div className="procedures-skeleton">
              {[0, 1, 2].map((row) => (
                <span key={row} className="skeleton" />
              ))}
            </div>
          </section>
        ) : activeRun ? (
          <RunCard key={activeRun.id} run={activeRun} lost={lost} onChanged={onChanged} />
        ) : (
          <section className="glass card run-card" aria-label="Run">
            <p className="empty-state">No run active. Start a Procedure to work it here.</p>
          </section>
        )}
      </div>
    </section>
  );
}
