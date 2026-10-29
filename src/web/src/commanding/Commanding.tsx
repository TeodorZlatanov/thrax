import { Fragment, useEffect, useRef, useState } from "react";

import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import {
  COMMAND_LIST_URL,
  historyUrl,
  type LibraryCommand,
  parseCommandHistory,
  parseCommandList,
  sendCommand,
} from "./commandingApi";
import { commandingContactView, type HistoryRow, historyRows, stageTone } from "./commandingView";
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
  /** Counts the Operator's choices, so choosing the same Command again still moves focus. */
  choice: number;
  sendBlocked: string | null;
  onSent: (id: string) => void;
};

function CommandForm({ command, choice, sendBlocked, onSent }: CommandFormProps) {
  const send = useRef<HTMLButtonElement>(null);
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  // A Command without arguments has nothing to fill in: focus goes straight to Send. The form is
  // keyed by its Command, so choosing another one starts it afresh.
  useEffect(() => {
    if (choice > 0) send.current?.focus();
  }, [choice]);
  if (command === null) {
    return (
      <section className="glass card command-form" aria-label="Command form">
        <p className="muted">Choose a Command from the library.</p>
      </section>
    );
  }
  const submit = async () => {
    setSending(true);
    setRefusal(null);
    try {
      onSent(await sendCommand(command));
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "Yamcs refused the Command.");
    } finally {
      setSending(false);
    }
  };
  return (
    <section className="glass card command-form" aria-labelledby="command-form-title">
      <div className="card-head">
        <h3 id="command-form-title">{command.name}</h3>
      </div>
      <p className="command-description">{command.description}</p>
      <div className="form-actions">
        <button
          ref={send}
          type="button"
          className="button primary"
          disabled={sendBlocked !== null || sending}
          aria-describedby={sendBlocked ? "send-blocked" : undefined}
          onClick={submit}
        >
          Send
        </button>
        {sendBlocked && (
          <p id="send-blocked" className="action-reason">
            {sendBlocked}
          </p>
        )}
      </div>
      {refusal && (
        <p className="form-error" role="alert">
          {refusal}
        </p>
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
export function Commanding({ passes, stations, contact, nowMs }: CommandingProps) {
  const library = usePoll(COMMAND_LIST_URL, COMMAND_LIST_POLL_MS, parseCommandList);
  const [lastSent, setLastSent] = useState("");
  const history = usePoll(historyUrl(nowMs), HISTORY_POLL_MS, parseCommandHistory, {
    refreshKey: lastSent,
  });
  const yamcsLost = isLost(history) || isLost(library);
  const [chosen, setChosen] = useState<LibraryCommand | null>(null);
  const [choice, setChoice] = useState(0);
  const choose = (command: LibraryCommand) => {
    setChosen(command);
    setChoice((count) => count + 1);
  };
  // Send again only fills the form: nothing goes up until Send is clicked.
  const sendAgain = (row: HistoryRow) => {
    const command = library.latest?.find((candidate) => candidate.name === row.command);
    if (command) choose(command);
  };
  const view = commandingContactView({
    contact: contact.latest,
    contactLost: isLost(contact),
    yamcsLost,
    passes,
    stations,
    nowMs,
  });
  const rows = history.latest === null ? null : historyRows(history.latest, nowMs);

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
          <NotesButton screen="commanding" className="screen-notes-button" />
        </div>
      </header>
      {yamcsLost && (
        <p className="commanding-paused" role="status">
          Commanding paused: Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      <div className="grid commanding-cards">
        <Library commands={library.latest} chosen={chosen} onChoose={choose} />
        <div className="commanding-main">
          <CommandForm
            key={chosen?.qualifiedName ?? "none"}
            command={chosen}
            choice={choice}
            sendBlocked={view.sendBlocked}
            onSent={setLastSent}
          />
          <History rows={rows} greyed={yamcsLost} onSendAgain={sendAgain} />
        </div>
      </div>
    </section>
  );
}
