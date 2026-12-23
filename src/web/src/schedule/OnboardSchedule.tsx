import { useEffect, useId, useRef, useState } from "react";

import { ArgumentField } from "../commanding/ArgumentField";
import {
  type Confirmation,
  confirmationFor,
  type FormValues,
  formProblems,
  withProblem,
} from "../commanding/commandForm";
import {
  commandListUrl,
  COMMAND_HISTORY,
  libraryFor,
  issueCommand,
  type LibraryCommand,
  parseCommandList,
  releaseCommand,
} from "../commanding/commandingApi";
import { type CommandingContactView, commandingContactView } from "../commanding/commandingView";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Select } from "../controls/Select";
import type { MissionAddresses } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { parseTimeText } from "../clock/timeText";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import {
  newestHousekeepingUrl,
  type OnboardOffset,
  onboardFromUtc,
  onboardLine,
  parseOnboardOffset,
} from "../telemetry/onboardTime";
import { useCurrentValues } from "../telemetry/useCurrentValues";
import { useYamcsRecord } from "../yamcsFeed/useYamcsRecord";
import {
  deleteValues,
  parseScheduleReport,
  SCHEDULE_DELETE,
  SCHEDULE_DISABLE,
  SCHEDULE_ENABLE,
  SCHEDULE_LIST,
  scheduleReportUrl,
} from "./scheduleApi";
import {
  reportLine,
  runTimeExample,
  runTimeProblem,
  type ScheduleRow,
  scheduleNotice,
  DEFAULT_MARGIN_MINUTES,
  DISABLE_CONFIRMATION,
  marginProblem,
  scheduleRows,
  scheduleStateView,
  stationAt,
  transmitWindow,
  type WindowPass,
  windowPasses,
} from "./scheduleView";
import "../commanding/Commanding.css";
import "./OnboardSchedule.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

const REPORT_POLL_MS = 2000;
// The Command list changes only when Yamcs restarts with a new database.
const COMMAND_LIST_POLL_MS = 30_000;

/**
 * The newest list report, wrapped so "no list has come down" (null) isn't mistaken for "Yamcs
 * hasn't answered yet". At module level, because `usePoll` restarts on every new `parse`.
 */
function parseWrappedReport(body: unknown) {
  return { latest: parseScheduleReport(body) };
}

type OnboardScheduleProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
};

/** Send a Command now during contact, or hold it in the next-pass queue. */
async function sendOrQueue(
  addresses: MissionAddresses,
  command: Pick<LibraryCommand, "name" | "arguments">,
  values: FormValues,
  sendNow: boolean,
  runAtMs: number | null = null,
): Promise<void> {
  const id = await issueCommand(addresses, command, values, runAtMs);
  if (sendNow) await releaseCommand(addresses, id);
}

type AddEntryProps = {
  commands: readonly LibraryCommand[];
  /** The onboard time offset last measured, which turns the UTC typed into onboard time. */
  offset: OnboardOffset | null;
  contact: CommandingContactView;
  yamcsLost: boolean;
  nowMs: number;
  onClose: () => void;
};

function AddEntry({ commands, offset, contact, yamcsLost, nowMs, onClose }: AddEntryProps) {
  const addresses = useMissionAddresses();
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
    const runAtMs = parseTimeText(runAt);
    if (command === null || runAtMs === null) return;
    setConfirming(null);
    setSending(true);
    setRefusal(null);
    try {
      await sendOrQueue(addresses, command, values, sendNow, onboardFromUtc(runAtMs, offset));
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
    <section className="surface card command-form schedule-form" aria-labelledby="add-entry-title">
      <div className="card-head">
        <h3 id="add-entry-title">Add entry</h3>
        <button type="button" className="button small" onClick={onClose}>
          Cancel
        </button>
      </div>
      <p className="command-description">
        The spacecraft stores the Command and runs it at this time, with or without a station in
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
          {timeProblem ? (
            <p id={`${timeId}-problem`} className="field-problem">
              {timeProblem}
            </p>
          ) : (
            parseTimeText(runAt) !== null && (
              <p className="field-help onboard-line">
                {onboardLine(parseTimeText(runAt) ?? 0, offset)}
              </p>
            )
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
                  formProblems(command, values)[argument.name] ?? null,
                ),
              )
            }
          />
        ))}
        <div className="form-actions">
          <OnlyFor role="operator">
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
          </OnlyFor>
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
          to={addresses.spacecraft}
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

type AddTransmitWindowProps = {
  passes: readonly WindowPass[];
  /** The onboard time offset last measured, which turns the window's UTC into onboard time. */
  offset: OnboardOffset | null;
  txOn: LibraryCommand | null;
  txOff: LibraryCommand | null;
  contact: CommandingContactView;
  yamcsLost: boolean;
  nowMs: number;
  onClose: () => void;
};

function formatUtc(ms: number): string {
  return `${new Date(ms).toISOString().slice(11, 19)} UTC`;
}

type MarginFieldProps = {
  label: string;
  value: string;
  problem: string | null;
  onChange: (value: string) => void;
  onLeave: () => void;
};

function MarginField({ label, value, problem, onChange, onLeave }: MarginFieldProps) {
  const id = useId();
  return (
    <div className="argument-field">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      <p id={`${id}-help`} className="field-help">
        0 to 30 min
      </p>
      <input
        id={id}
        className={problem ? "field-input mono invalid" : "field-input mono"}
        inputMode="numeric"
        value={value}
        aria-invalid={problem !== null}
        aria-describedby={`${id}-help${problem ? ` ${id}-problem` : ""}`}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onLeave}
      />
      {problem && (
        <p id={`${id}-problem`} className="field-problem">
          {problem}
        </p>
      )}
    </div>
  );
}

function AddTransmitWindow({
  passes,
  offset,
  txOn,
  txOff,
  contact,
  yamcsLost,
  nowMs,
  onClose,
}: AddTransmitWindowProps) {
  const addresses = useMissionAddresses();
  const form = useRef<HTMLFormElement>(null);
  const [passId, setPassId] = useState(passes[0]?.id ?? "");
  const [before, setBefore] = useState(String(DEFAULT_MARGIN_MINUTES));
  const [after, setAfter] = useState(String(DEFAULT_MARGIN_MINUTES));
  const [shown, setShown] = useState<{ before: string | null; after: string | null }>({
    before: null,
    after: null,
  });
  const [sending, setSending] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  useEffect(() => form.current?.querySelector<HTMLElement>("button")?.focus(), []);
  const pass = passes.find((candidate) => candidate.id === passId) ?? null;
  const margins = marginProblem(before) === null && marginProblem(after) === null;
  const planned =
    pass && margins ? transmitWindow(pass, Number(before), Number(after), nowMs) : null;
  const blocked =
    passes.length === 0 ? "No passes in the next 24 hours" : (planned?.problem ?? null);

  // TX ON goes first, so a window is never left with only its TX OFF stored.
  const add = async (sendNow: boolean) => {
    setShown({ before: marginProblem(before), after: marginProblem(after) });
    if (!planned || blocked || !txOn || !txOff) return;
    setSending(true);
    setRefusal(null);
    try {
      await sendOrQueue(addresses, txOn, {}, sendNow, onboardFromUtc(planned.onAtMs, offset));
      await sendOrQueue(addresses, txOff, {}, sendNow, onboardFromUtc(planned.offAtMs, offset));
      onClose();
    } catch (error) {
      setRefusal(error instanceof Error ? error.message : "Yamcs refused the Command.");
    } finally {
      setSending(false);
    }
  };
  const sendBlocked = blocked ?? contact.sendBlocked;
  return (
    <section className="surface card command-form schedule-form" aria-labelledby="add-window-title">
      <div className="card-head">
        <h3 id="add-window-title">Add transmit window</h3>
        <button type="button" className="button small" onClick={onClose}>
          Cancel
        </button>
      </div>
      <p className="command-description">
        TX ON before the Pass and TX OFF after it, so the transmitter draws power only while a
        station can listen.
      </p>
      <form
        ref={form}
        className="command-fields"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (sendBlocked === null) void add(true);
        }}
      >
        <div className="argument-field">
          <Select
            label="Pass"
            value={passId}
            options={
              passes.length === 0
                ? [{ value: "", label: "No passes in the next 24 hours" }]
                : passes.map((candidate) => ({ value: candidate.id, label: candidate.label }))
            }
            onChange={setPassId}
          />
        </div>
        <MarginField
          label="Switch on before AOS (min)"
          value={before}
          problem={shown.before}
          onChange={setBefore}
          onLeave={() => setShown((previous) => ({ ...previous, before: marginProblem(before) }))}
        />
        <MarginField
          label="Switch off after LOS (min)"
          value={after}
          problem={shown.after}
          onChange={setAfter}
          onLeave={() => setShown((previous) => ({ ...previous, after: marginProblem(after) }))}
        />
        {planned && (
          <p className="window-times mono">
            TX ON {formatUtc(planned.onAtMs)} · TX OFF {formatUtc(planned.offAtMs)}
          </p>
        )}
        <div className="form-actions">
          <OnlyFor role="operator">
            <div className="form-buttons">
              <button
                type="submit"
                className={sendBlocked ? "button" : "button primary"}
                disabled={sendBlocked !== null || sending}
                aria-describedby={sendBlocked ? "add-window-blocked" : undefined}
              >
                Add to schedule
              </button>
              <button
                type="button"
                className={sendBlocked && !blocked ? "button primary" : "button"}
                disabled={yamcsLost || sending || blocked !== null}
                onClick={() => void add(false)}
              >
                Queue for next pass
              </button>
            </div>
          </OnlyFor>
          {sendBlocked && (
            <p id="add-window-blocked" className="action-reason">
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
    </section>
  );
}

// Lucide radio-tower, 14 px: a TX ON or TX OFF row, so each Transmit window reads as a pair.
function TransmitterIcon() {
  return (
    <svg
      className="transmitter-icon"
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4.9 16.1C1 12.2 1 5.8 4.9 1.9" />
      <path d="M7.8 4.7a6.14 6.14 0 0 0-.8 7.5" />
      <circle cx="12" cy="9" r="2" />
      <path d="M16.2 4.8c2 2 2.26 5.11.8 7.47" />
      <path d="M19.1 1.9a9.96 9.96 0 0 1 0 14.1" />
      <path d="M9.5 18h5" />
      <path d="m8 22 4-11 4 11" />
    </svg>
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
    <section className="surface card schedule-entries" aria-labelledby="schedule-entries-title">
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
                  <td className="mono time">
                    {row.runAt.replace(" UTC", "")}
                    <span className="onboard-time">{row.onboard}</span>
                  </td>
                  <td className="mono">
                    {row.transmitter && <TransmitterIcon />}
                    {row.command}
                    {row.arguments && <span className="arguments"> {row.arguments}</span>}
                  </td>
                  <td className="row-actions">
                    {row.unconfirmed && (
                      <span className="chip neutral">SENT, NOT CONFIRMED YET</span>
                    )}
                    <OnlyFor role="operator">
                      <button
                        type="button"
                        className="button small"
                        disabled={greyed}
                        aria-label={`Delete ${row.command} at ${row.runAt}`}
                        onClick={() => onDelete(row)}
                      >
                        Delete
                      </button>
                    </OnlyFor>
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
  const addresses = useMissionAddresses();
  const history = useYamcsRecord(COMMAND_HISTORY);
  // Asked for again as soon as Yamcs is back, not at the next poll.
  const library = usePoll(commandListUrl(addresses), COMMAND_LIST_POLL_MS, parseCommandList, {
    refreshKey: String(history.lost),
  });
  const report = usePoll(scheduleReportUrl(addresses), REPORT_POLL_MS, parseWrappedReport);
  const offset = usePoll(newestHousekeepingUrl(addresses), REPORT_POLL_MS, parseOnboardOffset);
  const { snapshot: values } = useCurrentValues();
  const yamcsLost = history.lost || isLost(library) || isLost(report);
  const [adding, setAdding] = useState(false);
  const [windowing, setWindowing] = useState(false);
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
  const rows = loaded
    ? scheduleRows(latestReport, history.latest ?? [], nowMs, offset.latest)
    : null;
  const notice = rows === null ? null : scheduleNotice(latestReport, rows, view);
  const state = scheduleStateView(
    String(values?.SCHEDULE_STATE?.value ?? ""),
    String(values?.OBC_MODE?.value ?? ""),
  );
  const station =
    latestReport &&
    stationAt(latestReport.generationMs, passes, contact.latest?.last_passes ?? [], stations);

  // The Onboard Schedule's own Commands go up at once in contact, or wait in the next-pass queue.
  const sendScheduleCommand = async (
    command: Pick<LibraryCommand, "name" | "arguments">,
    values: FormValues,
  ) => {
    setError(null);
    try {
      await sendOrQueue(addresses, command, values, view.sendBlocked === null);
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
          <OnlyFor role="operator">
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
              className="button"
              disabled={windowing || library.latest === null}
              onClick={() => setWindowing(true)}
            >
              Add transmit window
            </button>
            <button
              type="button"
              className="button primary"
              disabled={adding || library.latest === null}
              onClick={() => setAdding(true)}
            >
              Add entry
            </button>
          </OnlyFor>
          <NotesButton screen="onboard-schedule" className="screen-notes-button" />
        </div>
      </header>
      <RoleReason role="operator" />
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
        {windowing && library.latest && (
          <AddTransmitWindow
            passes={windowPasses(passes, stations, nowMs)}
            offset={offset.latest}
            txOn={library.latest.find((command) => command.name === "TX_ON") ?? null}
            txOff={library.latest.find((command) => command.name === "TX_OFF") ?? null}
            contact={view}
            yamcsLost={yamcsLost}
            nowMs={nowMs}
            onClose={() => setWindowing(false)}
          />
        )}
        {adding && library.latest && (
          <AddEntry
            commands={libraryFor(library.latest, addresses.spacecraft)}
            offset={offset.latest}
            contact={view}
            yamcsLost={yamcsLost}
            nowMs={nowMs}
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
          to={addresses.spacecraft}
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
