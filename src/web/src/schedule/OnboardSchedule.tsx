import { useEffect, useId, useRef, useState } from "react";

import { ArgumentField } from "../commanding/ArgumentField";
import {
  argumentProblem,
  type Confirmation,
  confirmationFor,
  type FormValues,
  formProblems,
  withProblem,
} from "../commanding/commandForm";
import {
  COMMAND_LIST_URL,
  historyUrl,
  inLibrary,
  issueCommand,
  type LibraryCommand,
  parseCommandHistory,
  parseCommandList,
  releaseCommand,
} from "../commanding/commandingApi";
import { type CommandingContactView, commandingContactView } from "../commanding/commandingView";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Select } from "../controls/Select";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { parseBatchGet } from "../telemetry/yamcsApi";
import {
  deleteValues,
  parseScheduleReport,
  SCHEDULE_DELETE,
  SCHEDULE_DISABLE,
  SCHEDULE_ENABLE,
  SCHEDULE_LIST,
  SCHEDULE_REPORT_URL,
  STATE_VALUES_BODY,
  STATE_VALUES_URL,
} from "./scheduleApi";
import {
  parseRunTime,
  reportLine,
  runTimeExample,
  runTimeProblem,
  type ScheduleRow,
  scheduleNotice,
  DISABLE_CONFIRMATION,
  scheduleRows,
  scheduleStateView,
  stationAt,
} from "./scheduleView";
import "../commanding/Commanding.css";
import "./OnboardSchedule.css";

const HISTORY_POLL_MS = 1000;
const REPORT_POLL_MS = 2000;
// The Command list changes only when Yamcs restarts with a new database.
const COMMAND_LIST_POLL_MS = 30_000;

type OnboardScheduleProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
};

/** Send a Command now during contact, or hold it in the next-pass queue; returns its ID. */
async function sendOrQueue(
  command: Pick<LibraryCommand, "qualifiedName" | "arguments">,
  values: FormValues,
  sendNow: boolean,
  runAtMs: number | null = null,
): Promise<string> {
  const id = await issueCommand(command, values, runAtMs);
  if (sendNow) await releaseCommand(id, "accept");
  return id;
}

type AddEntryProps = {
  commands: readonly LibraryCommand[];
  contact: CommandingContactView;
  yamcsLost: boolean;
  nowMs: number;
  onAdded: (id: string) => void;
  onClose: () => void;
};

function AddEntry({ commands, contact, yamcsLost, nowMs, onAdded, onClose }: AddEntryProps) {
  const timeId = useId();
  const form = useRef<HTMLFormElement>(null);
  const time = useRef<HTMLInputElement>(null);
  const [runAt, setRunAt] = useState("");
  const [timeProblem, setTimeProblem] = useState<string | null>(null);
  const [commandName, setCommandName] = useState("");
  const [values, setValues] = useState<FormValues>({});
  const [shown, setShown] = useState<Record<string, string>>({});
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<(Confirmation & { sendNow: boolean }) | null>(null);
  useEffect(() => time.current?.focus(), []);
  const command = commands.find((candidate) => candidate.name === commandName) ?? null;

  const add = async (sendNow: boolean) => {
    const runAtMs = parseRunTime(runAt);
    if (command === null || runAtMs === null) return;
    setConfirming(null);
    setSending(true);
    setRefusal(null);
    try {
      onAdded(await sendOrQueue(command, values, sendNow, runAtMs));
      onClose();
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "Yamcs refused the Command.");
    } finally {
      setSending(false);
    }
  };
  const submit = (sendNow: boolean) => {
    const problem = runTimeProblem(runAt, nowMs);
    setTimeProblem(problem);
    const problems = command ? formProblems(command, values) : {};
    setShown(problems);
    if (problem) {
      time.current?.focus();
      return;
    }
    if (command === null) {
      form.current?.querySelector<HTMLElement>("[data-command-choice] button")?.focus();
      return;
    }
    const first = command.arguments.find((argument) => problems[argument.name]);
    if (first) {
      form.current
        ?.querySelector<HTMLElement>(`[data-argument="${first.name}"] :is(input, button)`)
        ?.focus();
      return;
    }
    const confirmation = confirmationFor(command, values, "schedule");
    if (confirmation) setConfirming({ ...confirmation, sendNow });
    else void add(sendNow);
  };
  const sendBlocked = contact.sendBlocked;
  return (
    <section className="glass card command-form schedule-form" aria-labelledby="add-entry-title">
      <div className="card-head">
        <h3 id="add-entry-title">Add entry</h3>
        <button type="button" className="button small" onClick={onClose}>
          Cancel
        </button>
      </div>
      <p className="command-description">
        BALKAN-2-SIM stores the Command and runs it at this time, with or without a station in
        contact.
      </p>
      <form
        ref={form}
        className="command-fields"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (sendBlocked === null) submit(true);
        }}
      >
        <div className="argument-field">
          <label htmlFor={timeId} className="field-label">
            Run at (UTC)
          </label>
          <p id={`${timeId}-help`} className="field-help">
            As {runTimeExample(nowMs)}
          </p>
          <input
            id={timeId}
            ref={time}
            className={timeProblem ? "field-input mono invalid" : "field-input mono"}
            value={runAt}
            aria-invalid={timeProblem !== null}
            aria-describedby={`${timeId}-help${timeProblem ? ` ${timeId}-problem` : ""}`}
            onChange={(event) => setRunAt(event.target.value)}
            onBlur={() => setTimeProblem(runTimeProblem(runAt, nowMs))}
          />
          {timeProblem && (
            <p id={`${timeId}-problem`} className="field-problem">
              {timeProblem}
            </p>
          )}
        </div>
        <div className="argument-field" data-command-choice>
          <Select
            label="Command"
            value={commandName}
            options={[
              { value: "", label: "Choose a Command" },
              ...commands.map((candidate) => ({ value: candidate.name, label: candidate.name })),
            ]}
            onChange={(name) => {
              setCommandName(name);
              setValues({});
              setShown({});
            }}
          />
        </div>
        {command?.arguments.map((argument) => (
          <ArgumentField
            key={`${command.name}-${argument.name}`}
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
          <div className="form-buttons">
            <button
              type="submit"
              className={sendBlocked ? "button" : "button primary"}
              disabled={sendBlocked !== null || sending}
              aria-describedby={sendBlocked ? "add-entry-blocked" : undefined}
            >
              Add to schedule
            </button>
            <button
              type="button"
              className={sendBlocked ? "button primary" : "button"}
              disabled={yamcsLost || sending}
              onClick={() => submit(false)}
            >
              Queue for next pass
            </button>
          </div>
          {sendBlocked && (
            <p id="add-entry-blocked" className="action-reason">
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
          onConfirm={() => void add(confirming.sendNow)}
          onCancel={() => setConfirming(null)}
        >
          {confirming.body}
        </ConfirmDialog>
      )}
    </section>
  );
}

type EntriesProps = {
  rows: readonly ScheduleRow[] | null;
  notice: string | null;
  greyed: boolean;
  onDelete: (row: ScheduleRow) => void;
};

function Entries({ rows, notice, greyed, onDelete }: EntriesProps) {
  return (
    <section className="glass card schedule-entries" aria-labelledby="schedule-entries-title">
      <div className="card-head">
        <h3 id="schedule-entries-title">Entries</h3>
        <span className="muted history-span">Soonest first</span>
      </div>
      {notice && <p className="empty-state">{notice}</p>}
      {rows === null ? (
        <div className="history-skeleton" aria-busy="true">
          {[0, 1, 2].map((row) => (
            <span key={row} className="skeleton" />
          ))}
        </div>
      ) : (
        rows.length > 0 && (
          <table className={greyed ? "history-table greyed" : "history-table"}>
            <thead>
              <tr>
                <th scope="col">Runs (UTC)</th>
                <th scope="col">Command</th>
                <th scope="col">
                  <span className="visually-hidden">Status</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key} className={row.unconfirmed ? "unconfirmed" : undefined}>
                  <td className="mono time">{row.runAt.replace(" UTC", "")}</td>
                  <td className="mono">
                    {row.command}
                    {row.arguments && <span className="arguments"> {row.arguments}</span>}
                  </td>
                  <td className="row-actions">
                    {row.unconfirmed && (
                      <span className="chip neutral">SENT, NOT CONFIRMED YET</span>
                    )}
                    <button
                      type="button"
                      className="button small"
                      disabled={greyed}
                      aria-label={`Delete ${row.command} at ${row.runAt}`}
                      onClick={() => onDelete(row)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}
    </section>
  );
}

/** The Onboard Schedule screen (S6): plan Commands that BALKAN-2-SIM runs on time, alone. */
export function OnboardSchedule({ passes, stations, contact, nowMs }: OnboardScheduleProps) {
  const library = usePoll(COMMAND_LIST_URL, COMMAND_LIST_POLL_MS, parseCommandList);
  const [lastSent, setLastSent] = useState("");
  const history = usePoll(historyUrl(nowMs), HISTORY_POLL_MS, parseCommandHistory, {
    refreshKey: lastSent,
  });
  // Wrapped, so "no list has come down" (null) isn't mistaken for "Yamcs hasn't answered yet".
  const report = usePoll(SCHEDULE_REPORT_URL, REPORT_POLL_MS, (body) => ({
    latest: parseScheduleReport(body),
  }));
  const values = usePoll(STATE_VALUES_URL, REPORT_POLL_MS, parseBatchGet, {
    postJson: STATE_VALUES_BODY,
  });
  const yamcsLost = isLost(history) || isLost(library) || isLost(report);
  const [adding, setAdding] = useState(false);
  const [confirmingDisable, setConfirmingDisable] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const view = commandingContactView({
    contact: contact.latest,
    contactLost: isLost(contact),
    yamcsLost,
    passes,
    stations,
    nowMs,
  });
  const loaded = history.latest !== null && report.latest !== null;
  const latestReport = report.latest?.latest ?? null;
  const rows = loaded ? scheduleRows(latestReport, history.latest ?? [], nowMs) : null;
  const notice = rows === null ? null : scheduleNotice(latestReport, rows, view);
  const state = scheduleStateView(
    String(values.latest?.SCHEDULE_STATE?.value ?? ""),
    String(values.latest?.OBC_MODE?.value ?? ""),
  );
  const station =
    latestReport &&
    stationAt(latestReport.generationMs, passes, contact.latest?.last_passes ?? [], stations);

  // The Onboard Schedule's own Commands go up at once in contact, or wait in the next-pass queue.
  const sendScheduleCommand = async (
    command: Pick<LibraryCommand, "qualifiedName" | "arguments">,
    values: FormValues,
  ) => {
    setError(null);
    try {
      setLastSent(await sendOrQueue(command, values, view.sendBlocked === null));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Yamcs refused the Command.");
    }
  };

  return (
    <section className="screen onboard-schedule" aria-labelledby="onboard-schedule-title">
      <header className="screen-head">
        <div>
          <div className="schedule-title">
            <h1 id="onboard-schedule-title">Onboard Schedule</h1>
            {state && <span className={`chip ${state.tone}`}>{state.chip}</span>}
          </div>
          <p className="screen-line">
            {latestReport ? reportLine(latestReport, station) : view.line}
          </p>
        </div>
        <div className="actions">
          {state?.action === "enable" && (
            <button
              type="button"
              className="button"
              disabled={yamcsLost}
              onClick={() => void sendScheduleCommand(SCHEDULE_ENABLE, {})}
            >
              Enable schedule
            </button>
          )}
          {state?.action === "disable" && (
            <button
              type="button"
              className="button"
              disabled={yamcsLost}
              onClick={() => setConfirmingDisable(true)}
            >
              Disable schedule
            </button>
          )}
          <button
            type="button"
            className="button"
            disabled={yamcsLost}
            onClick={() => void sendScheduleCommand(SCHEDULE_LIST, {})}
          >
            Request list
          </button>
          <button
            type="button"
            className="button primary"
            disabled={adding || library.latest === null}
            onClick={() => setAdding(true)}
          >
            Add entry
          </button>
          <NotesButton screen="onboard-schedule" className="screen-notes-button" />
        </div>
      </header>
      {yamcsLost && (
        <p className="commanding-paused" role="status">
          Commanding paused: Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      {error && (
        <p className="commanding-paused" role="alert">
          {error}
        </p>
      )}
      {state?.line && <p className="schedule-suspended">{state.line}</p>}
      <div className="schedule-cards">
        {adding && library.latest && (
          <AddEntry
            commands={library.latest.filter(inLibrary)}
            contact={view}
            yamcsLost={yamcsLost}
            nowMs={nowMs}
            onAdded={setLastSent}
            onClose={() => setAdding(false)}
          />
        )}
        <Entries
          rows={rows}
          notice={notice}
          greyed={yamcsLost}
          onDelete={(row) =>
            void sendScheduleCommand(SCHEDULE_DELETE, deleteValues(row.apid, row.sequenceCount))
          }
        />
      </div>
      {confirmingDisable && (
        <ConfirmDialog
          title={DISABLE_CONFIRMATION.title}
          confirm={DISABLE_CONFIRMATION.confirm}
          onConfirm={() => {
            setConfirmingDisable(false);
            void sendScheduleCommand(SCHEDULE_DISABLE, {});
          }}
          onCancel={() => setConfirmingDisable(false)}
        >
          {DISABLE_CONFIRMATION.body}
        </ConfirmDialog>
      )}
    </section>
  );
}
