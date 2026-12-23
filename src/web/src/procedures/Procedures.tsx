import { useId, useState } from "react";

import {
  COMMAND_HISTORY,
  commandListUrl,
  type LibraryCommand,
  parseCommandList,
} from "../commanding/commandingApi";
import {
  commandingContactView,
  type CommandingContactView,
  type HistoryRow,
  historyRows,
} from "../commanding/commandingView";
import { OtherRuns } from "./OtherRuns";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { Who } from "../names/Who";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import { CommandStepSend, CommandStepVerification } from "./CommandStepSend";
import {
  abortRun,
  activeRunUrl,
  parseActiveRun,
  parseProcedures,
  parseRun,
  parseRunSummaries,
  pastRunsUrl,
  proceduresUrl,
  type Run,
  runUrl,
  signOffStep,
  skipStep,
  startRun,
} from "./proceduresApi";
import {
  checkView,
  commandStepView,
  headerLine,
  lastRunText,
  pastRunRows,
  startProblem,
  type StepRow,
  stepRows,
} from "./proceduresView";
import "./Procedures.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

// The list only changes when ops restarts with new files; the active run changes as it is worked.
const PROCEDURES_POLL_MS = 30_000;
const ACTIVE_RUN_POLL_MS = 2000;

// The Command list changes only when Yamcs restarts with a new database.
const COMMAND_LIST_POLL_MS = 30_000;

/** Why a step's Send can't go: "Waits for AOS · PLANA in 1:23:45" outside contact, else as S5. */
function sendBlockedText(view: CommandingContactView): string | null {
  if (view.sendBlocked !== null && view.nextUplink !== null) {
    return `Waits for AOS · ${view.nextUplink}`;
  }
  return view.sendBlocked;
}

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

/** What a Command step needs from S5: the library, the history, and whether Send can go now. */
type StepCommanding = {
  library: readonly LibraryCommand[] | null;
  history: readonly HistoryRow[] | null;
  sendBlocked: string | null;
};

type CurrentStepProps = {
  row: StepRow;
  run: Run;
  lost: boolean;
  commanding: StepCommanding;
  onChanged: (run: Run) => void;
};

/** The step waiting for the Operator, in the Accent inner card, with Sign off and Skip. */
function CurrentStep({ row, run, lost, commanding, onChanged }: CurrentStepProps) {
  const addresses = useMissionAddresses();
  const [skipping, setSkipping] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const { step } = row;
  const record = run.step_records.at(-1);
  const openedAt = record?.opened_at ?? run.started_at;
  const check = step.kind === "check" ? checkView(step, run.reading, openedAt) : null;
  const sent =
    step.kind === "command"
      ? commandStepView(record?.command_id ?? null, commanding.history)
      : null;
  const canSignOff =
    step.kind === "instruction" ||
    check?.kind === "fresh" ||
    (sent?.phase === "sent" && sent.ended);
  const signOff = (fail = false) => {
    setSending(true);
    setProblem(null);
    signOffStep(addresses, run, row.index, fail)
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
      {step.kind === "command" && sent?.phase === "unsent" && (
        <OnlyFor role="operator">
          <CommandStepSend
            step={step}
            run={run}
            index={row.index}
            library={commanding.library}
            sendBlocked={commanding.sendBlocked}
            lost={lost}
            onChanged={onChanged}
          />
        </OnlyFor>
      )}
      {sent?.phase === "sent" && <CommandStepVerification row={sent.row} />}
      <OnlyFor role="operator">
        {skipping ? (
          <ReasonForm
            label="Why skip this step?"
            submit="Skip step"
            disabled={lost}
            onSubmit={(reason) => skipStep(addresses, run, row.index, reason).then(onChanged)}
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
      </OnlyFor>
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
        <Who by={row.by} />
        {row.value !== null && <span className="mono">{row.value}</span>}
        {row.verification && <span className="muted">Verification {row.verification}</span>}
        {row.reason && <span className="muted">{row.reason}</span>}
      </p>
    </div>
  );
}

// A finished run never changes, so its record is read once and then rarely.
const RECORD_POLL_MS = 60_000;
// The past runs change as runs start and end; a change of ours asks again at once.
const PAST_RUNS_POLL_MS = 15_000;

/** A past run's record, in the run card's place: every step's outcome, time, reason and value. */
function RunRecord({ runId, nowMs, onBack }: { runId: number; nowMs: number; onBack: () => void }) {
  const addresses = useMissionAddresses();
  const record = usePoll(runUrl(addresses, runId), RECORD_POLL_MS, parseRun);
  const run = record.latest;
  const summary = run && pastRunRows([run], nowMs)[0];
  return (
    <section className="surface card run-card run-record" aria-labelledby="run-record-title">
      <div className="card-head">
        <h3 id="run-record-title">{run ? `${run.title} v${run.version}` : "Run record"}</h3>
        <button type="button" className="button small" onClick={onBack}>
          Back
        </button>
      </div>
      {run === null || summary === null ? (
        isLost(record) ? (
          <p className="run-retrying" role="status">
            The ops service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <div className="procedures-skeleton" aria-busy="true">
            {[0, 1, 2].map((row) => (
              <span key={row} className="skeleton" />
            ))}
          </div>
        )
      ) : (
        <>
          <p className="step-record run-record-line">
            <span className={`chip ${summary.tone}`}>{run.outcome}</span>
            <span className="mono muted">
              {summary.started} to {summary.ended}
            </span>
            <Who by={run.by} prefix="Started by " />
            <Who
              by={run.ended_by}
              prefix={run.outcome === "ABORTED" ? "Aborted by " : "Completed by "}
            />
            {run.reason && <span className="muted">{run.reason}</span>}
          </p>
          <ol className="run-steps">
            {stepRows(run).map((row) => (
              <li
                key={row.index}
                className={`run-step ${row.state === "done" ? "done" : "later"}${row.tone ? ` ${row.tone}` : ""}`}
              >
                <span className="step-number" aria-hidden="true">
                  {row.number}
                </span>
                <span className="visually-hidden">Step {row.number}</span>
                {row.state === "done" ? (
                  <DoneStep row={row} />
                ) : (
                  <div className="done-step">
                    <p className="step-text">{row.text}</p>
                    <p className="step-record muted">
                      {row.state === "current" ? "Current step" : "Not done"}
                    </p>
                  </div>
                )}
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}

type PastRunsProps = {
  nowMs: number;
  /** Changes when a run of ours starts or ends, so the card asks again at once. */
  refreshKey: string;
  shownRunId: number | null;
  /** Open a run's record; null for the active run, which the run card already works. */
  onOpen: (runId: number | null) => void;
};

/** The last 20 runs, newest first, each opening its record; the active one opens the run card. */
function PastRuns({ nowMs, refreshKey, shownRunId, onOpen }: PastRunsProps) {
  const addresses = useMissionAddresses();
  const runs = usePoll(pastRunsUrl(addresses), PAST_RUNS_POLL_MS, parseRunSummaries, {
    refreshKey,
  });
  const rows = runs.latest && pastRunRows(runs.latest, nowMs);
  return (
    <section
      className={`surface card past-runs${isLost(runs) ? " greyed" : ""}`}
      aria-labelledby="past-runs-title"
    >
      <div className="card-head">
        <h3 id="past-runs-title">Past runs</h3>
        <span className="muted past-runs-span">Last 20</span>
      </div>
      {rows === null ? (
        <div className="procedures-skeleton" aria-busy="true">
          {[0, 1].map((row) => (
            <span key={row} className="skeleton" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <p className="empty-state">No runs yet.</p>
      ) : (
        <table className="past-runs-table">
          <thead>
            <tr>
              <th scope="col">Procedure</th>
              <th scope="col">Started (UTC)</th>
              <th scope="col">Ended (UTC)</th>
              <th scope="col">Outcome</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id} className={row.id === shownRunId ? "shown" : undefined}>
                <td>
                  <button
                    type="button"
                    className="text-link"
                    aria-label={`Open the record of ${row.procedure}, started ${row.started}`}
                    onClick={() => onOpen(row.outcome === "ACTIVE" ? null : row.id)}
                  >
                    {row.procedure}
                  </button>
                </td>
                <td className="mono">{row.started}</td>
                <td className="mono">{row.ended}</td>
                <td>
                  <span className={`chip ${row.tone}`}>{row.outcome}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

type RunCardProps = {
  run: Run;
  lost: boolean;
  commanding: StepCommanding;
  onChanged: (run: Run) => void;
};

/** The active run: its steps in order, the current one open, and Abort in the head. */
function RunCard({ run, lost, commanding, onChanged }: RunCardProps) {
  const addresses = useMissionAddresses();
  const [aborting, setAborting] = useState(false);
  const rows = stepRows(run);
  return (
    <section
      className={`surface card run-card${lost ? " greyed" : ""}`}
      aria-labelledby="run-title"
    >
      <div className="card-head">
        <h3 id="run-title">
          {run.title} v{run.version}
        </h3>
        <OnlyFor role="operator">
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
        </OnlyFor>
      </div>
      {lost && (
        <p className="run-retrying" role="status">
          The ops service isn&apos;t responding. Retrying.
        </p>
      )}
      <OnlyFor role="operator">
        {aborting && (
          <ReasonForm
            label="Why abort the run?"
            submit="Abort run"
            disabled={lost}
            onSubmit={(reason) => abortRun(addresses, run, reason).then(onChanged)}
            onCancel={() => setAborting(false)}
          />
        )}
      </OnlyFor>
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
              <CurrentStep
                row={row}
                run={run}
                lost={lost}
                commanding={commanding}
                onChanged={onChanged}
              />
            )}
            {row.state === "done" && <DoneStep row={row} />}
            {row.state === "later" && <p className="step-text">{row.text}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}

type ProceduresProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll, which says whether a Command can go up. */
  contact: Poll<Contact>;
  nowMs: number;
  /** A run whose record to open first, as a Logbook entry asks; null opens the active run. */
  initialRunId: number | null;
};

/** S10: the Procedures, the active run worked one step at a time, and the runs before it. */
export function Procedures({ passes, stations, contact, nowMs, initialRunId }: ProceduresProps) {
  const addresses = useMissionAddresses();
  const procedures = usePoll(proceduresUrl(addresses), PROCEDURES_POLL_MS, parseProcedures);
  const [changes, setChanges] = useState(0);
  const active = usePoll(activeRunUrl(addresses), ACTIVE_RUN_POLL_MS, parseActive, {
    refreshKey: String(changes),
  });
  // The run a change answered with, shown until the poll answers again; a changed refreshKey
  // drops any answer already in flight, so the next one is newer than the change.
  const [changed, setChanged] = useState<{ run: Run; before: unknown } | null>(null);
  if (changed && active.latest !== changed.before) setChanged(null);
  const [startError, setStartError] = useState<string | null>(null);
  const [shownRunId, setShownRunId] = useState<number | null>(initialRunId);
  const lost = isLost(active) || isLost(procedures);
  const run = changed ? changed.run : (active.latest?.run ?? null);
  const activeRun = run?.outcome === "ACTIVE" ? run : null;
  // S5's library is read only while the current step is a Command step.
  const currentStep = activeRun?.steps[activeRun.step_records.at(-1)?.index ?? -1];
  const commandStep = currentStep?.kind === "command";
  const history = useYamcsRecord(COMMAND_HISTORY);
  const library = usePoll(
    commandStep ? commandListUrl(addresses) : null,
    COMMAND_LIST_POLL_MS,
    parseCommandList,
    // Asked for again as soon as Yamcs is back, not at the next poll.
    { refreshKey: String(history.lost) },
  );
  const contactView = commandingContactView({
    contact: contact.latest,
    contactLost: isLost(contact),
    yamcsLost: commandStep && (history.lost || isLost(library)),
    passes,
    stations,
    nowMs,
  });
  const commanding: StepCommanding = {
    library: library.latest,
    history: history.latest === null ? null : historyRows(history.latest, nowMs),
    sendBlocked: sendBlockedText(contactView),
  };
  const onChanged = (next: Run) => {
    setChanged({ run: next, before: active.latest });
    setChanges((count) => count + 1);
    setShownRunId(null);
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
      <RoleReason role="operator" />
      <OtherRuns />
      <div className="procedures-layout">
        <section
          className={`surface card procedure-list${lost ? " greyed" : ""}`}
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
                        <p className="muted procedure-steps">
                          {procedure.steps.length} steps · {lastRunText(procedure, nowMs)}
                        </p>
                      ) : (
                        <p className="procedure-problem">Can&apos;t be run: {procedure.problem}</p>
                      )}
                    </div>
                    {procedure.problem === null && (
                      <OnlyFor role="operator">
                        <button
                          type="button"
                          className="button small"
                          disabled={lost || problem !== null}
                          title={problem ?? undefined}
                          onClick={() => {
                            setStartError(null);
                            startRun(addresses, procedure.id)
                              .then(onChanged)
                              .catch((error: unknown) => setStartError((error as Error).message));
                          }}
                        >
                          Start
                        </button>
                      </OnlyFor>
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
        <div className="procedures-runs">
          {shownRunId !== null ? (
            <RunRecord
              key={shownRunId}
              runId={shownRunId}
              nowMs={nowMs}
              onBack={() => setShownRunId(null)}
            />
          ) : active.latest === null ? (
            <section className="surface card run-card" aria-busy="true">
              <div className="procedures-skeleton">
                {[0, 1, 2].map((row) => (
                  <span key={row} className="skeleton" />
                ))}
              </div>
            </section>
          ) : activeRun ? (
            <RunCard
              key={activeRun.id}
              run={activeRun}
              lost={lost}
              commanding={commanding}
              onChanged={onChanged}
            />
          ) : (
            <section className="surface card run-card" aria-label="Run">
              <p className="empty-state">No run active. Start a Procedure to work it here.</p>
            </section>
          )}
          <PastRuns
            nowMs={nowMs}
            refreshKey={`${changes}:${activeRun?.id ?? "none"}`}
            shownRunId={shownRunId}
            onOpen={setShownRunId}
          />
        </div>
      </div>
    </section>
  );
}
