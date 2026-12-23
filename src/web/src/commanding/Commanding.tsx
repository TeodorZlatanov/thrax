import { Fragment, useEffect, useRef, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { UnbrokenDates } from "../controls/UnbrokenDates";
import type { MissionAddresses } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { Who } from "../names/Who";
import { useYamcsChanges, whoChangedCommand, type YamcsChange } from "../yamcsFeed/yamcsChanges";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { imagesUrl, parseImages } from "../payload/payloadApi";
import { catalogued, deleteConfirmation } from "../payload/payloadView";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { SpacecraftView } from "../spacecraftView/SpacecraftView";
import { readViewPreference, saveViewPreference } from "../spacecraftView/viewPreference";
import type { Contact } from "../telemetry/contactApi";
import {
  type Action,
  type Confirmation,
  confirmationFor,
  type FormValues,
  formProblems,
  isRisky,
  riskyEffect,
  riskyName,
  withProblem,
} from "./commandForm";
import {
  commandListUrl,
  libraryFor,
  libraryGroups,
  type LibraryCommand,
  parseCommandList,
  issueCommand,
  type QueuedCommand,
  releaseCommand,
  removeCommand,
} from "./commandingApi";
import {
  commandingContactView,
  type HistoryRow,
  type QueueRow,
  queueRows,
  stageTone,
} from "./commandingView";
import { ArgumentField } from "./ArgumentField";
import { useCommandHistory } from "./useCommandHistory";
import "./Commanding.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

// The Command list changes only when Yamcs restarts with a new database.
const COMMAND_LIST_POLL_MS = 30_000;
const IMAGES_POLL_MS = 30_000;

type CommandingProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  /** The AOS notice opened this screen for its queue: focus moves there. */
  focusQueue: boolean;
  onQueueFocused: () => void;
  /** The Attitude screen opened this one for a Command: its row opens, and focus moves there. */
  commandToShow: string | null;
  onCommandShown: () => void;
};

type LibraryProps = {
  commands: readonly LibraryCommand[] | null;
  chosen: LibraryCommand | null;
  onChoose: (command: LibraryCommand) => void;
};

function Library({ commands, chosen, onChoose }: LibraryProps) {
  const list = useRef<HTMLDivElement>(null);
  // Up and Down move between the rows, as in a list, on through the next group.
  const move = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const step = event.key === "ArrowDown" ? 1 : event.key === "ArrowUp" ? -1 : 0;
    if (step === 0 || !list.current) return;
    event.preventDefault();
    const rows = [...list.current.querySelectorAll("button")];
    const next = (rows.indexOf(event.currentTarget) + step + rows.length) % rows.length;
    rows[next]?.focus();
  };
  return (
    <section className="surface card command-library" aria-labelledby="command-library-title">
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
        <div ref={list}>
          {libraryGroups(commands).map((group) => (
            <div key={group.name} className="library-group">
              <h4>{group.name}</h4>
              <ul className="library-rows" aria-label={group.name}>
                {group.commands.map((command) => (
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
                      onKeyDown={move}
                    >
                      <span className="mono">{command.name}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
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
  /** Hears the arguments as they change, for the 3D view to show what they would do. */
  onValues: (values: FormValues) => void;
};

function CommandForm({
  command,
  initialValues,
  choice,
  sendBlocked,
  yamcsLost,
  onValues,
}: CommandFormProps) {
  const addresses = useMissionAddresses();
  const form = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState<FormValues>(initialValues);
  useEffect(() => onValues(values), [onValues, values]);
  const [shown, setShown] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<
    (Confirmation & { action: Action; typed?: string }) | null
  >(null);
  // Deleting an Image asks for its file name, which only the catalogue knows.
  const images = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  // Focus goes to the first argument, or straight to Send for a Command without arguments. The
  // form is keyed by its Command, so choosing another one starts it afresh.
  useEffect(() => {
    if (choice > 0) form.current?.querySelector<HTMLElement>("input, button")?.focus();
  }, [choice]);
  if (command === null) {
    return (
      <section className="surface card command-form" aria-label="Command form">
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
      const id = await issueCommand(addresses, command, values);
      if (action === "send") await releaseCommand(addresses, id);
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
    if (command.name === "PAYLOAD_DELETE") {
      const image = catalogued(images.latest ?? [], Number(values.image_number));
      const { confirm, typed, ...asked } = deleteConfirmation([image]);
      const verb = { send: confirm, queue: "Queue the delete", schedule: "Schedule the delete" };
      setConfirming({ ...asked, typed: typed ?? undefined, confirm: verb[action], action });
      return;
    }
    const confirmation = confirmationFor(command, values, action);
    if (confirmation) setConfirming({ ...confirmation, action });
    else void send(action);
  };
  return (
    <section className="surface card command-form" aria-labelledby="command-form-title">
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
                  formProblems(command, values)[argument.name] ?? null,
                ),
              )
            }
          />
        ))}
        <div className="form-actions">
          {/* The main action is Send in contact, and Queue for next pass outside it. */}
          <OnlyFor role="operator">
            <div className="form-buttons">
              <button
                type="submit"
                className={sendBlocked ? "button" : "button primary"}
                disabled={sendBlocked !== null || sending}
                aria-describedby={sendBlocked ? "send-blocked" : undefined}
              >
                Send to {addresses.spacecraft.name}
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
          </OnlyFor>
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
          to={addresses.spacecraft}
          title={confirming.title}
          confirm={confirming.confirm}
          typed={confirming.typed}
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
      className="surface card next-pass-queue"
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
                  <OnlyFor role="operator">
                    <button
                      type="button"
                      className="button small"
                      disabled={greyed}
                      onClick={() => onRemove(row.id)}
                    >
                      Remove
                    </button>
                  </OnlyFor>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

/** A Command's stage as a chip in its colour, as the command history shows it. */
export function StageChip({ row }: { row: HistoryRow }) {
  return <span className={`chip stage-chip ${stageTone(row.stage)}`}>{row.stage}</span>;
}

type HistoryProps = {
  rows: readonly HistoryRow[] | null;
  /** Yamcs isn't answering: the last rows stay, greyed. */
  greyed: boolean;
  /** Beside the 3D view: each row's report stands under its Command, not in a column of its own. */
  narrow: boolean;
  onSendAgain: (row: HistoryRow) => void;
  commandToShow: string | null;
  onCommandShown: () => void;
};

// Yamcs's own command history, which keeps every Command forever.
function olderCommandsUrl(addresses: MissionAddresses): string {
  return `/yamcs/commanding/history?c=${encodeURIComponent(addresses.yamcsInstance)}`;
}

function HistoryDetails({ row, changes }: { row: HistoryRow; changes: readonly YamcsChange[] }) {
  const released = whoChangedCommand(changes, "release", row.id);
  const removed = whoChangedCommand(changes, "remove", row.id);
  return (
    <dl className="history-details">
      {(
        [
          ["Queued by", row.by],
          ["Released by", released],
          ["Removed by", removed],
        ] as const
      ).map(
        ([label, by]) =>
          by && (
            <div key={label}>
              <dt>{label}</dt>
              <dd>
                <Who by={by} />
              </dd>
            </div>
          ),
      )}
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

/** A Command's name that may break after an underscore, for a narrow column. */
function BreakableName({ name }: { name: string }) {
  const words = name.split("_");
  return words.map((word, index) => (
    <Fragment key={word}>
      {word}
      {index < words.length - 1 && (
        <>
          _<wbr />
        </>
      )}
    </Fragment>
  ));
}

function History({
  rows,
  greyed,
  narrow,
  onSendAgain,
  commandToShow,
  onCommandShown,
}: HistoryProps) {
  const addresses = useMissionAddresses();
  const [expanded, setExpanded] = useState<string | null>(commandToShow);
  const changes = useYamcsChanges(addresses, rows?.map((row) => row.stage).join() ?? "");
  const ready = commandToShow !== null && rows !== null;
  useEffect(() => {
    if (!ready) return;
    // Focus scrolls its row into sight; one that has since left the 24 hours has none.
    document.getElementById(`history-toggle-${commandToShow}`)?.focus();
    onCommandShown();
  }, [ready, commandToShow, onCommandShown]);
  const sendAgain = (row: HistoryRow) =>
    row.stage === "TIMED OUT" && (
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
    );
  return (
    <section className="surface card command-history" aria-labelledby="command-history-title">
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
              {!narrow && <th scope="col">Report</th>}
              {!narrow && (
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              )}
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
                        id={`history-toggle-${row.id}`}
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
                      <Who by={row.by} />
                    </td>
                    <td className="mono">
                      {narrow ? <BreakableName name={row.command} /> : row.command}
                      {row.arguments && (
                        <span className="arguments">
                          {" "}
                          <UnbrokenDates text={row.arguments} />
                        </span>
                      )}
                      {row.automatic && (
                        <>
                          {" "}
                          <span className="chip automatic-chip">AUTOMATIC PASS</span>
                        </>
                      )}
                      {narrow && <span className="message under">{row.message}</span>}
                    </td>
                    <td>
                      <StageChip row={row} />
                      {narrow && sendAgain(row)}
                    </td>
                    {!narrow && <td className="message">{row.message}</td>}
                    {!narrow && <td className="row-actions">{sendAgain(row)}</td>}
                  </tr>
                  {open && (
                    <tr id={detailsId} className="history-expanded">
                      <td colSpan={narrow ? 3 : 5}>
                        <HistoryDetails row={row} changes={changes} />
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
        href={olderCommandsUrl(addresses)}
        target="_blank"
        rel="noopener noreferrer"
      >
        Older Commands in Yamcs
      </a>
    </section>
  );
}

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
  commandToShow,
  onCommandShown,
}: CommandingProps) {
  const addresses = useMissionAddresses();
  const { rows, queue, historyLost } = useCommandHistory(nowMs);
  // Asked for again as soon as Yamcs is back, not at the next poll.
  const library = usePoll(commandListUrl(addresses), COMMAND_LIST_POLL_MS, parseCommandList, {
    refreshKey: String(historyLost),
  });
  const yamcsLost = historyLost || queue.lost || isLost(library);
  const [chosen, setChosen] = useState<LibraryCommand | null>(null);
  const [initialValues, setInitialValues] = useState<FormValues>({});
  const [choice, setChoice] = useState(0);
  const [releasing, setReleasing] = useState(false);
  const [confirmingRelease, setConfirmingRelease] = useState(false);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [formValues, setFormValues] = useState<FormValues>({});
  const [viewShown, setViewShown] = useState(readViewPreference);
  const showView = (shown: boolean) => {
    setViewShown(shown);
    saveViewPreference(shown);
    // The button that did it is gone, so focus moves to the one that undoes it.
    viewToggled.current = true;
  };
  const viewToggled = useRef(false);
  const screen = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!viewToggled.current) return;
    viewToggled.current = false;
    screen.current?.querySelector<HTMLElement>(viewShown ? ".hide-view" : ".show-view")?.focus();
  }, [viewShown]);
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
  const risky = riskyHeld(queued, library.latest ?? []);
  const canRelease = view.sendBlocked === null && queued.length > 0 && !releasing;

  // The held Commands go up in the order they were queued, one at a time.
  const releaseQueue = async () => {
    setConfirmingRelease(false);
    setReleasing(true);
    setQueueError(null);
    try {
      for (const command of queued) await releaseCommand(addresses, command.id);
    } catch (error) {
      setQueueError(error instanceof Error ? error.message : "Yamcs refused the release.");
    } finally {
      setReleasing(false);
    }
  };
  const remove = async (id: string) => {
    setQueueError(null);
    try {
      await removeCommand(addresses, id);
    } catch (error) {
      setQueueError(error instanceof Error ? error.message : "Yamcs refused to remove it.");
    }
  };

  return (
    <section
      ref={screen}
      className={viewShown ? "screen commanding with-view" : "screen commanding"}
      aria-labelledby="commanding-title"
    >
      <header className="screen-head">
        <div>
          <h1 id="commanding-title">Commanding</h1>
          <p className={view.warning ? "screen-line contact-warning" : "screen-line"}>
            {view.line}
          </p>
        </div>
        <div className="actions">
          {!viewShown && (
            <button type="button" className="button show-view" onClick={() => showView(true)}>
              Show the view
            </button>
          )}
          <OnlyFor role="operator">
            <button
              type="button"
              className="button"
              disabled={!canRelease}
              onClick={() => (risky.length > 0 ? setConfirmingRelease(true) : void releaseQueue())}
            >
              Release queue ({queued.length})
            </button>
          </OnlyFor>
          <NotesButton screen="commanding" className="screen-notes-button" />
        </div>
      </header>
      <RoleReason role="operator" />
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
          commands={library.latest && libraryFor(library.latest, addresses.spacecraft)}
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
            onValues={setFormValues}
          />
          <QueueCard
            rows={queue.latest === null ? null : queueRows(queued)}
            target={view.target}
            greyed={yamcsLost}
            onRemove={(id) => void remove(id)}
          />
          <History
            rows={rows}
            greyed={yamcsLost}
            narrow={viewShown}
            onSendAgain={sendAgain}
            commandToShow={commandToShow}
            onCommandShown={onCommandShown}
          />
        </div>
        {viewShown && (
          <SpacecraftView
            key={addresses.mission}
            passes={passes}
            stations={stations}
            contact={contact}
            history={rows}
            chosen={
              chosen && {
                name: chosen.name,
                values: formValues,
                valid: Object.keys(formProblems(chosen, formValues)).length === 0,
              }
            }
            nowMs={nowMs}
            onHide={() => showView(false)}
          />
        )}
      </div>
      {confirmingRelease && (
        <ConfirmDialog
          to={addresses.spacecraft}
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
