import { Fragment, useEffect, useId, useRef, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Select } from "../controls/Select";

import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import {
  type Action,
  argumentHelp,
  argumentLabel,
  argumentProblem,
  type Confirmation,
  confirmationFor,
  type FormValues,
  formProblems,
  isRisky,
  riskyEffect,
  riskyName,
} from "./commandForm";
import {
  type CommandArgument,
  COMMAND_LIST_URL,
  historyUrl,
  parseVerificationReports,
  reportsUrl,
  type LibraryCommand,
  parseCommandHistory,
  parseCommandList,
  issueCommand,
  parseQueue,
  QUEUE_URL,
  type QueuedCommand,
  releaseCommand,
} from "./commandingApi";
import {
  commandingContactView,
  type HistoryRow,
  historyRows,
  type QueueRow,
  queueRows,
  stageTone,
} from "./commandingView";
import "./Commanding.css";

// Once a second, so each stage shows as Yamcs records it.
const HISTORY_POLL_MS = 1000;
// The Command list changes only when Yamcs restarts with a new database.
const COMMAND_LIST_POLL_MS = 30_000;

type CommandingProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  /** The AOS notice opened this screen for its queue: focus moves there. */
  focusQueue: boolean;
  onQueueFocused: () => void;
};

type LibraryProps = {
  commands: readonly LibraryCommand[] | null;
  chosen: LibraryCommand | null;
  onChoose: (command: LibraryCommand) => void;
};

function Library({ commands, chosen, onChoose }: LibraryProps) {
  const list = useRef<HTMLUListElement>(null);
  // Up and Down move between the rows, as in a list.
  const move = (event: React.KeyboardEvent, index: number) => {
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (step === 0 || !commands) return;
    event.preventDefault();
    const next = (index + step + commands.length) % commands.length;
    list.current?.querySelectorAll("button")[next]?.focus();
  };
  return (
    <section className="glass card command-library" aria-labelledby="command-library-title">
      <div className="card-head">
        <h3 id="command-library-title">Command library</h3>
      </div>
      {commands === null ? (
        <ul className="library-rows" aria-busy="true">
          {[0, 1, 2].map((row) => (
            <li key={row} className="library-skeleton">
              <span className="skeleton chip-skeleton" />
              <span className="skeleton name-skeleton" />
            </li>
          ))}
        </ul>
      ) : (
        <ul className="library-rows" ref={list}>
          {commands.map((command, index) => (
            <li key={command.qualifiedName}>
              <button
                type="button"
                className={
                  command.qualifiedName === chosen?.qualifiedName
                    ? "library-row chosen"
                    : "library-row"
                }
                aria-pressed={command.qualifiedName === chosen?.qualifiedName}
                onClick={() => onChoose(command)}
                onKeyDown={(event) => move(event, index)}
              >
                <span className="chip group-chip">{command.group}</span>
                <span className="mono">{command.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

type CommandFormProps = {
  command: LibraryCommand | null;
  /** What the form starts with, as Send again fills it. */
  initialValues: FormValues;
  /** Counts the Operator's choices, so choosing the same Command again still moves focus. */
  choice: number;
  /** Why Send can't release a Command now; null during contact. */
  sendBlocked: string | null;
  /** Yamcs isn't answering, so nothing can even be queued. */
  yamcsLost: boolean;
  onSent: (id: string) => void;
};

type ArgumentFieldProps = {
  argument: CommandArgument;
  value: string;
  problem: string | null;
  onChange: (value: string) => void;
  onLeave: () => void;
};

function ArgumentField({ argument, value, problem, onChange, onLeave }: ArgumentFieldProps) {
  const id = useId();
  const label = argumentLabel(argument);
  const help = argumentHelp(argument);
  const problemId = `${id}-problem`;
  return (
    <div className="argument-field" data-argument={argument.name}>
      {argument.kind === "enumeration" ? (
        <Select
          label={label}
          value={value}
          options={[
            { value: "", label: `Choose a ${label}` },
            ...argument.choices.map((choice) => ({ value: choice, label: choice })),
          ]}
          onChange={onChange}
        />
      ) : (
        <>
          <label htmlFor={id} className="field-label">
            {label}
          </label>
          {help && (
            <p id={`${id}-help`} className="field-help">
              {help}
            </p>
          )}
          <input
            id={id}
            className={problem ? "field-input mono invalid" : "field-input mono"}
            inputMode="numeric"
            value={value}
            aria-invalid={problem !== null}
            aria-describedby={[help ? `${id}-help` : "", problem ? problemId : ""].join(" ").trim()}
            onChange={(event) => onChange(event.target.value)}
            onBlur={onLeave}
          />
        </>
      )}
      {problem && (
        <p id={problemId} className="field-problem">
          {problem}
        </p>
      )}
    </div>
  );
}

/** The problems shown, with `name`'s set to `problem`, or taken away when it is null. */
function withProblem(
  shown: Readonly<Record<string, string>>,
  name: string,
  problem: string | null,
): Record<string, string> {
  const next = { ...shown };
  if (problem === null) delete next[name];
  else next[name] = problem;
  return next;
}

function CommandForm({
  command,
  initialValues,
  choice,
  sendBlocked,
  yamcsLost,
  onSent,
}: CommandFormProps) {
  const form = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState<FormValues>(initialValues);
  const [shown, setShown] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<(Confirmation & { action: Action }) | null>(null);
  // Focus goes to the first argument, or straight to Send for a Command without arguments. The
  // form is keyed by its Command, so choosing another one starts it afresh.
  useEffect(() => {
    if (choice > 0) form.current?.querySelector<HTMLElement>("input, button")?.focus();
  }, [choice]);
  if (command === null) {
    return (
      <section className="glass card command-form" aria-label="Command form">
        <p className="muted">Choose a Command from the library.</p>
      </section>
    );
  }
  const problems = formProblems(command, values);
  // Every Command waits in the next-pass queue; Send releases its own at once.
  const send = async (action: Action) => {
    setConfirming(null);
    setSending(true);
    setRefusal(null);
    try {
      const id = await issueCommand(command, values);
      if (action === "send") await releaseCommand(id, "accept");
      onSent(id);
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "Yamcs refused the Command.");
    } finally {
      setSending(false);
    }
  };
  const submit = (action: Action) => {
    setShown(problems);
    const first = command.arguments.find((argument) => problems[argument.name]);
    if (first) {
      form.current
        ?.querySelector<HTMLElement>(`[data-argument="${first.name}"] :is(input, button)`)
        ?.focus();
      return;
    }
    const confirmation = confirmationFor(command, values, action);
    if (confirmation) setConfirming({ ...confirmation, action });
    else void send(action);
  };
  return (
    <section className="glass card command-form" aria-labelledby="command-form-title">
      <div className="card-head">
        <h3 id="command-form-title">{command.name}</h3>
      </div>
      <p className="command-description">{command.description}</p>
      <form
        ref={form}
        className="command-fields"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (sendBlocked === null) submit("send");
        }}
      >
        {command.arguments.map((argument) => (
          <ArgumentField
            key={argument.name}
            argument={argument}
            value={values[argument.name] ?? ""}
            problem={shown[argument.name] ?? null}
            onChange={(value) => {
              setValues((previous) => ({ ...previous, [argument.name]: value }));
              if (argument.kind === "enumeration") {
                setShown((previous) => withProblem(previous, argument.name, null));
              }
            }}
            onLeave={() =>
              setShown((previous) =>
                withProblem(
                  previous,
                  argument.name,
                  argumentProblem(argument, values[argument.name] ?? ""),
                ),
              )
            }
          />
        ))}
        <div className="form-actions">
          {/* The main action is Send in contact, and Queue for next pass outside it. */}
          <div className="form-buttons">
            <button
              type="submit"
              className={sendBlocked ? "button" : "button primary"}
              disabled={sendBlocked !== null || sending}
              aria-describedby={sendBlocked ? "send-blocked" : undefined}
            >
              Send
            </button>
            <button
              type="button"
              className={sendBlocked ? "button primary" : "button"}
              disabled={yamcsLost || sending}
              onClick={() => submit("queue")}
            >
              Queue for next pass
            </button>
          </div>
          {sendBlocked && (
            <p id="send-blocked" className="action-reason">
              {sendBlocked}
            </p>
          )}
        </div>
      </form>
      {refusal && (
        <p className="form-error" role="alert">
          {refusal}
        </p>
      )}
      {confirming && (
        <ConfirmDialog
          title={confirming.title}
          confirm={confirming.confirm}
          onConfirm={() => void send(confirming.action)}
          onCancel={() => setConfirming(null)}
        >
          {confirming.body}
        </ConfirmDialog>
      )}
    </section>
  );
}

type QueueCardProps = {
  rows: readonly QueueRow[] | null;
  target: string | null;
  greyed: boolean;
  onRemove: (id: string) => void;
};

function QueueCard({ rows, target, greyed, onRemove }: QueueCardProps) {
  return (
    <section
      id="next-pass-queue"
      className="glass card next-pass-queue"
      aria-labelledby="next-pass-queue-title"
      tabIndex={-1}
    >
      <div className="card-head">
        <h3 id="next-pass-queue-title">Next-pass queue</h3>
        {target && <span className="chip info">Target: {target}</span>}
      </div>
      {rows === null ? (
        <div className="history-skeleton" aria-busy="true">
          <span className="skeleton" />
        </div>
      ) : rows.length === 0 ? (
        <p className="empty-state">
          Nothing queued. Outside a pass, Queue for next pass keeps Commands here until you release
          them.
        </p>
      ) : (
        <table className={greyed ? "history-table greyed" : "history-table"}>
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Command</th>
              <th scope="col">Queued (UTC)</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.id}>
                <td className="mono queue-number">{row.number}</td>
                <td className="mono">
                  {row.command}
                  {row.arguments && <span className="arguments"> {row.arguments}</span>}
                </td>
                <td className="mono time">{row.queuedAt}</td>
                <td className="row-actions">
                  <button
                    type="button"
                    className="button small"
                    disabled={greyed}
                    onClick={() => onRemove(row.id)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function StageChip({ row }: { row: HistoryRow }) {
  return <span className={`chip stage-chip ${stageTone(row.stage)}`}>{row.stage}</span>;
}

type HistoryProps = {
  rows: readonly HistoryRow[] | null;
  /** Yamcs isn't answering: the last rows stay, greyed. */
  greyed: boolean;
  onSendAgain: (row: HistoryRow) => void;
};

// Yamcs's own command history, which keeps every Command forever.
const OLDER_COMMANDS_URL = "/yamcs/commanding/history?c=thrax";

function HistoryDetails({ row }: { row: HistoryRow }) {
  return (
    <dl className="history-details">
      {row.steps.map((step) => (
        <div key={step.name}>
          <dt>{step.name}</dt>
          <dd className="mono">
            {step.status}
            {step.time && ` · ${step.time} UTC`}
          </dd>
        </div>
      ))}
      <div>
        <dt>Sequence count</dt>
        <dd className="mono">{row.sequenceCount ?? "Not sent yet"}</dd>
      </div>
      {row.runAtMs !== null && (
        <div>
          <dt>Runs</dt>
          <dd className="mono">
            {new Date(row.runAtMs).toISOString().slice(0, 19).replace("T", " ")} UTC
          </dd>
        </div>
      )}
      {row.run !== null && (
        <div>
          <dt>Run</dt>
          <dd>{row.run}</dd>
        </div>
      )}
      <div>
        <dt>Report</dt>
        <dd>{row.message}</dd>
      </div>
    </dl>
  );
}

function History({ rows, greyed, onSendAgain }: HistoryProps) {
  const [expanded, setExpanded] = useState<string | null>(null);
  return (
    <section className="glass card command-history" aria-labelledby="command-history-title">
      <div className="card-head">
        <h3 id="command-history-title">Command history</h3>
        <span className="muted history-span">Last 24 hours</span>
      </div>
      {rows === null ? (
        <div className="history-skeleton" aria-busy="true">
          {[0, 1, 2].map((row) => (
            <span key={row} className="skeleton" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        <p className="empty-state">
          No Commands sent yet. Choose one from the library to send the first.
        </p>
      ) : (
        <table className={greyed ? "history-table greyed" : "history-table"}>
          <thead>
            <tr>
              <th scope="col">Sent (UTC)</th>
              <th scope="col">Command</th>
              <th scope="col">Stage</th>
              <th scope="col">Report</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const open = expanded === row.id;
              const detailsId = `history-details-${row.id}`;
              return (
                <Fragment key={row.id}>
                  <tr
                    className={open ? "history-row open" : "history-row"}
                    onClick={() => setExpanded(open ? null : row.id)}
                  >
                    <td className="mono time">
                      <button
                        type="button"
                        className="row-toggle"
                        aria-expanded={open}
                        aria-controls={detailsId}
                        aria-label={`${row.command} sent ${row.sentAt} UTC: ${open ? "hide" : "show"} each stage`}
                        onClick={(event) => {
                          event.stopPropagation();
                          setExpanded(open ? null : row.id);
                        }}
                      >
                        {row.sentAt}
                      </button>
                    </td>
                    <td className="mono">
                      {row.command}
                      {row.arguments && <span className="arguments"> {row.arguments}</span>}
                    </td>
                    <td>
                      <StageChip row={row} />
                    </td>
                    <td className="message">{row.message}</td>
                    <td className="row-actions">
                      {row.stage === "TIMED OUT" && (
                        <button
                          type="button"
                          className="button small"
                          onClick={(event) => {
                            event.stopPropagation();
                            onSendAgain(row);
                          }}
                        >
                          Send again
                        </button>
                      )}
                    </td>
                  </tr>
                  {open && (
                    <tr id={detailsId} className="history-expanded">
                      <td colSpan={5}>
                        <HistoryDetails row={row} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
      <a
        className="older-commands"
        href={OLDER_COMMANDS_URL}
        target="_blank"
        rel="noopener noreferrer"
      >
        Older Commands in Yamcs
      </a>
    </section>
  );
}

/** The Commanding screen (S5): send a Command during contact and follow it to completion. */
/** The Commands held in the queue that need a second confirmation, as the release dialog lists them. */
function riskyHeld(
  queued: readonly QueuedCommand[],
  library: readonly LibraryCommand[],
): { id: string; name: string; effect: string }[] {
  return queued.flatMap((held) => {
    const command = library.find((candidate) => candidate.name === held.name);
    if (!command || !isRisky(command, held.values)) return [];
    return [
      {
        id: held.id,
        name: riskyName(command, held.values),
        effect: riskyEffect(command, held.values),
      },
    ];
  });
}

/** The Commanding screen (S5): send a Command during contact and follow it to completion. */
export function Commanding({
  passes,
  stations,
  contact,
  nowMs,
  focusQueue,
  onQueueFocused,
}: CommandingProps) {
  const library = usePoll(COMMAND_LIST_URL, COMMAND_LIST_POLL_MS, parseCommandList);
  const [lastSent, setLastSent] = useState("");
  const history = usePoll(historyUrl(nowMs), HISTORY_POLL_MS, parseCommandHistory, {
    refreshKey: lastSent,
  });
  const queue = usePoll(QUEUE_URL, HISTORY_POLL_MS, parseQueue, { refreshKey: lastSent });
  const reports = usePoll(reportsUrl(nowMs), HISTORY_POLL_MS, parseVerificationReports);
  const yamcsLost = isLost(history) || isLost(library) || isLost(queue);
  const [chosen, setChosen] = useState<LibraryCommand | null>(null);
  const [initialValues, setInitialValues] = useState<FormValues>({});
  const [choice, setChoice] = useState(0);
  const [releasing, setReleasing] = useState(false);
  const [confirmingRelease, setConfirmingRelease] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);
  const choose = (command: LibraryCommand, values: FormValues = {}) => {
    setChosen(command);
    setInitialValues(values);
    setChoice((count) => count + 1);
  };
  // Send again only fills the form: nothing goes up until Send is clicked.
  const sendAgain = (row: HistoryRow) => {
    const command = library.latest?.find((candidate) => candidate.name === row.command);
    if (command) choose(command, row.values);
  };
  const view = commandingContactView({
    contact: contact.latest,
    contactLost: isLost(contact),
    yamcsLost,
    passes,
    stations,
    nowMs,
  });
  useEffect(() => {
    if (!focusQueue) return;
    document.getElementById("next-pass-queue")?.focus();
    onQueueFocused();
  }, [focusQueue, onQueueFocused]);
  const queued = queue.latest ?? [];
  const held = queue.latest === null ? null : new Set(queued.map((command) => command.id));
  const rows =
    history.latest === null ? null : historyRows(history.latest, nowMs, held, reports.latest ?? []);
  const risky = riskyHeld(queued, library.latest ?? []);
  const canRelease = view.sendBlocked === null && queued.length > 0 && !releasing;

  // The held Commands go up in the order they were queued, one at a time.
  const releaseQueue = async () => {
    setConfirmingRelease(false);
    setReleasing(true);
    setQueueError(null);
    try {
      for (const command of queued) await releaseCommand(command.id, "accept");
    } catch (error) {
      setQueueError(error instanceof Error ? error.message : "Yamcs refused the release.");
    } finally {
      setReleasing(false);
      setLastSent(`release-${Date.now()}`);
    }
  };
  const remove = async (id: string) => {
    setQueueError(null);
    try {
      await releaseCommand(id, "reject");
    } catch (error) {
      setQueueError(error instanceof Error ? error.message : "Yamcs refused to remove it.");
    } finally {
      setLastSent(`remove-${id}`);
    }
  };

  return (
    <section className="screen commanding" aria-labelledby="commanding-title">
      <header className="screen-head">
        <div>
          <h1 id="commanding-title">Commanding</h1>
          <p className={view.warning ? "screen-line contact-warning" : "screen-line"}>
            {view.line}
          </p>
        </div>
        <div className="actions">
          <button
            type="button"
            className="button"
            disabled={!canRelease}
            onClick={() => (risky.length > 0 ? setConfirmingRelease(true) : void releaseQueue())}
          >
            Release queue ({queued.length})
          </button>
          <NotesButton screen="commanding" className="screen-notes-button" />
        </div>
      </header>
      {yamcsLost && (
        <p className="commanding-paused" role="status">
          Commanding paused: Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      {queueError && (
        <p className="commanding-paused" role="alert">
          {queueError}
        </p>
      )}
      <div className="grid commanding-cards">
        <Library
          commands={library.latest}
          chosen={chosen}
          onChoose={(command) => choose(command)}
        />
        <div className="commanding-main">
          <CommandForm
            key={choice}
            command={chosen}
            initialValues={initialValues}
            choice={choice}
            sendBlocked={view.sendBlocked}
            yamcsLost={yamcsLost}
            onSent={setLastSent}
          />
          <QueueCard
            rows={queue.latest === null ? null : queueRows(queued)}
            target={view.target}
            greyed={yamcsLost}
            onRemove={(id) => void remove(id)}
          />
          <History rows={rows} greyed={yamcsLost} onSendAgain={sendAgain} />
        </div>
      </div>
      {confirmingRelease && (
        <ConfirmDialog
          title={`Release ${queued.length} queued ${queued.length === 1 ? "Command" : "Commands"}?`}
          confirm="Release queue"
          onConfirm={() => void releaseQueue()}
          onCancel={() => setConfirmingRelease(false)}
        >
          <ul className="risky-list">
            {risky.map((command) => (
              <li key={command.id}>
                <span className="mono">{command.name}</span>
                <span>{command.effect}</span>
              </li>
            ))}
          </ul>
        </ConfirmDialog>
      )}
    </section>
  );
}
