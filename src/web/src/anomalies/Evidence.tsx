import { useId, useState } from "react";

import type { MissionAlarm } from "../alarms/useAlarms";
import { parsePastAlarms, pastAlarmsUrl } from "../alarms/alarmsApi";
import { Select } from "../controls/Select";
import { logbookUrl, parseLogbook } from "../logbook/logbookApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { usePoll } from "../polling/usePoll";
import { parseRunSummaries, pastRunsUrl } from "../procedures/proceduresApi";
import { PARAMETERS } from "../telemetry/parameters";
import type { PlotRange } from "../telemetry/plotRange";
import { type Anomaly, addLink, addView, type LinkKind } from "./anomaliesApi";
import {
  alarmChoices,
  entryChoices,
  type LinkChoice,
  type LinkOpens,
  linkOpens,
  runChoices,
  timeText,
  viewProblems,
  viewRange,
  viewText,
} from "./anomaliesView";
import { OnlyFor } from "../session/OnlyFor";

const PARAMETER_OPTIONS = PARAMETERS.map((parameter) => ({
  value: parameter.name,
  label: parameter.label,
}));
// The picker's lists only need to be fresh when it opens.
const PICKER_POLL_MS = 30_000;
const HOUR_MS = 3_600_000;

type ViewFormProps = {
  anomaly: Anomaly;
  nowMs: number;
  disabled: boolean;
  onAdded: (anomaly: Anomaly) => void;
  onCancel: () => void;
};

/** Add Telemetry view: a parameter, and a UTC start and end, the end after the start. */
function ViewForm({ anomaly, nowMs, disabled, onAdded, onCancel }: ViewFormProps) {
  const addresses = useMissionAddresses();
  const id = useId();
  const [parameter, setParameter] = useState(PARAMETERS[0].name);
  // It starts on the last hour, the commonest view of something just seen.
  const [start, setStart] = useState(() => timeText(Math.floor(nowMs / 60_000) * 60_000 - HOUR_MS));
  const [end, setEnd] = useState(() => timeText(Math.floor(nowMs / 60_000) * 60_000));
  const [shown, setShown] = useState<{ start?: string; end?: string }>({});
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      className="anomaly-form view-form"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        const problems = viewProblems(start, end);
        setShown(problems);
        if (problems.start || problems.end) return;
        setSending(true);
        setProblem(null);
        const toIso = (text: string) => `${text.trim().replace(" ", "T")}Z`;
        addView(addresses, anomaly.number, { parameter, start: toIso(start), end: toIso(end) })
          .then(onAdded)
          .catch((error: unknown) => setProblem((error as Error).message))
          .finally(() => setSending(false));
      }}
    >
      <Select
        label="Parameter"
        value={parameter}
        options={PARAMETER_OPTIONS}
        onChange={setParameter}
      />
      <div className="view-times">
        <label className="field-label" htmlFor={`${id}-start`}>
          Start (UTC)
        </label>
        <input
          id={`${id}-start`}
          className={shown.start ? "field-input mono invalid" : "field-input mono"}
          value={start}
          aria-invalid={shown.start ? true : undefined}
          aria-describedby={shown.start ? `${id}-start-problem` : undefined}
          onChange={(event) => setStart(event.target.value)}
        />
        {shown.start && (
          <p id={`${id}-start-problem`} className="field-problem">
            {shown.start}
          </p>
        )}
        <label className="field-label" htmlFor={`${id}-end`}>
          End (UTC)
        </label>
        <input
          id={`${id}-end`}
          className={shown.end ? "field-input mono invalid" : "field-input mono"}
          value={end}
          aria-invalid={shown.end ? true : undefined}
          aria-describedby={shown.end ? `${id}-end-problem` : undefined}
          onChange={(event) => setEnd(event.target.value)}
        />
        {shown.end && (
          <p id={`${id}-end-problem`} className="field-problem">
            {shown.end}
          </p>
        )}
      </div>
      <div className="form-buttons">
        <button type="submit" className="button primary small" disabled={disabled || sending}>
          Save view
        </button>
        <button type="button" className="button small" onClick={onCancel}>
          Cancel
        </button>
      </div>
      {problem && (
        <p className="anomaly-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}

const PICKER_TABS: readonly { kind: LinkKind; label: string }[] = [
  { kind: "alarm", label: "Alarms" },
  { kind: "entry", label: "Logbook entries" },
  { kind: "run", label: "Procedure runs" },
];

type LinkPickerProps = {
  anomaly: Anomaly;
  nowMs: number;
  /** S9's open alarms, which the archive doesn't list until they are over. */
  openAlarms: readonly MissionAlarm[];
  disabled: boolean;
  onLinked: (anomaly: Anomaly) => void;
  onClose: () => void;
};

/** Link: recent alarms, Logbook entries and runs, each linked with the label it reads as now. */
function LinkPicker({ anomaly, nowMs, openAlarms, disabled, onLinked, onClose }: LinkPickerProps) {
  const addresses = useMissionAddresses();
  const [tab, setTab] = useState<LinkKind>("alarm");
  const [problem, setProblem] = useState<string | null>(null);
  const past = usePoll(
    tab === "alarm" ? pastAlarmsUrl(addresses, nowMs) : null,
    PICKER_POLL_MS,
    parsePastAlarms,
  );
  const entries = usePoll(
    tab === "entry" ? logbookUrl(addresses, { limit: "50" }) : null,
    PICKER_POLL_MS,
    parseLogbook,
  );
  const runs = usePoll(
    tab === "run" ? pastRunsUrl(addresses) : null,
    PICKER_POLL_MS,
    parseRunSummaries,
  );
  const linked = new Set(anomaly.links.map((link) => `${link.kind}:${link.target}`));
  // The archive and the open list both hold this spacecraft's alarms only.
  const own = openAlarms.filter((alarm) => alarm.mission === addresses.mission);
  let choices: LinkChoice[] | null = null;
  if (tab === "alarm") choices = alarmChoices([...own, ...(past.latest ?? [])], nowMs);
  if (tab === "entry") choices = entries.latest && entryChoices(entries.latest, nowMs);
  if (tab === "run") choices = runs.latest && runChoices(runs.latest, nowMs);
  return (
    <div className="link-picker" role="group" aria-label="Link evidence">
      <div className="link-tabs" role="tablist" aria-label="What to link">
        {PICKER_TABS.map((each) => (
          <button
            key={each.kind}
            type="button"
            role="tab"
            aria-selected={tab === each.kind}
            className={`chip toggle${tab === each.kind ? " info" : ""}`}
            onClick={() => setTab(each.kind)}
          >
            {each.label}
          </button>
        ))}
        <button type="button" className="button small link-done" onClick={onClose}>
          Done
        </button>
      </div>
      {choices === null ? (
        <p className="muted">Reading the recent ones.</p>
      ) : choices.length === 0 ? (
        <p className="muted">None in the last days.</p>
      ) : (
        <ul className="link-choices">
          {choices.map((choice) => {
            const done = linked.has(`${choice.kind}:${choice.target}`);
            return (
              <li key={`${choice.kind}:${choice.target}`}>
                <span className="link-choice-label">{choice.label}</span>
                <button
                  type="button"
                  className="button small"
                  disabled={disabled || done}
                  onClick={() => {
                    setProblem(null);
                    addLink(addresses, anomaly.number, {
                      kind: choice.kind,
                      target: choice.target,
                      label: choice.label,
                    })
                      .then(onLinked)
                      .catch((error: unknown) => setProblem((error as Error).message));
                  }}
                >
                  {done ? "Linked" : "Link"}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {problem && (
        <p className="anomaly-problem" role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}

const LINK_KINDS: Record<LinkKind, string> = { alarm: "Alarm", entry: "Entry", run: "Run" };

type EvidenceProps = {
  anomaly: Anomaly;
  nowMs: number;
  openAlarms: readonly MissionAlarm[];
  disabled: boolean;
  /** Its spacecraft is retired: its records can be opened, and no screen that shows it flying. */
  retired: boolean;
  onChanged: (anomaly: Anomaly) => void;
  onOpenTelemetry: (parameter: string, range: PlotRange) => void;
  onOpenLink: (opens: LinkOpens) => void;
};

/** An Anomaly's saved Telemetry views and links, with Add Telemetry view and Link. */
export function Evidence({
  anomaly,
  nowMs,
  openAlarms,
  disabled,
  retired,
  onChanged,
  onOpenTelemetry,
  onOpenLink,
}: EvidenceProps) {
  const [open, setOpen] = useState<"view" | "link" | null>(null);
  return (
    <>
      <h4 className="anomaly-section">Telemetry views</h4>
      {anomaly.views.length === 0 ? (
        <p className="muted evidence-empty">No views saved.</p>
      ) : (
        <ul className="evidence-list">
          {anomaly.views.map((view) => (
            <li key={view.id}>
              <span className="mono">{viewText(view)}</span>
              {!retired && (
                <button
                  type="button"
                  className="text-link"
                  onClick={() => onOpenTelemetry(view.parameter, viewRange(view))}
                >
                  Open in Telemetry
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <h4 className="anomaly-section">Links</h4>
      {anomaly.links.length === 0 ? (
        <p className="muted evidence-empty">Nothing linked.</p>
      ) : (
        <ul className="evidence-list">
          {anomaly.links.map((link) => {
            const opens = linkOpens(link);
            return (
              <li key={link.id}>
                <span className="chip">{LINK_KINDS[link.kind]}</span>
                {opens && !(retired && opens.screen === "procedures") ? (
                  <button type="button" className="text-link" onClick={() => onOpenLink(opens)}>
                    {link.label}
                  </button>
                ) : (
                  <span>{link.label}</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {open === null && (
        <OnlyFor role="operator">
          <div className="anomaly-actions evidence-actions">
            <button
              type="button"
              className="button small"
              disabled={disabled}
              onClick={() => setOpen("view")}
            >
              Add Telemetry view
            </button>
            <button
              type="button"
              className="button small"
              disabled={disabled}
              onClick={() => setOpen("link")}
            >
              Link
            </button>
          </div>
        </OnlyFor>
      )}
      {open === "view" && (
        <OnlyFor role="operator">
          <ViewForm
            anomaly={anomaly}
            nowMs={nowMs}
            disabled={disabled}
            onAdded={(changed) => {
              setOpen(null);
              onChanged(changed);
            }}
            onCancel={() => setOpen(null)}
          />
        </OnlyFor>
      )}
      {open === "link" && (
        <OnlyFor role="operator">
          <LinkPicker
            anomaly={anomaly}
            nowMs={nowMs}
            openAlarms={openAlarms}
            disabled={disabled}
            onLinked={onChanged}
            onClose={() => setOpen(null)}
          />
        </OnlyFor>
      )}
    </>
  );
}
