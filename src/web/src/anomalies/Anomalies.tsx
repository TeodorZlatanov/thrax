import { useId, useMemo, useState } from "react";

import type { MissionAlarm } from "../alarms/useAlarms";
import { UnbrokenDates } from "../controls/UnbrokenDates";
import { MissionAddressesProvider } from "../mission/MissionAddressesProvider";
import {
  isLive,
  type MissionAddresses,
  shiftRecords,
  spacecraftAddresses,
} from "../mission/missionAddresses";
import { SpacecraftFilter } from "../mission/SpacecraftFilter";
import { useSpacecraftFilter } from "../mission/useSpacecraftFilter";
import { SpacecraftName } from "../mission/SpacecraftName";
import { spacecraftOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import type { PlotRange } from "../telemetry/plotRange";
import {
  type Anomaly,
  anomaliesUrl,
  anomalyUrl,
  changeAnomalyState,
  editAnomaly,
  openAnomaly,
  parseAnomalies,
  parseAnomaly,
} from "./anomaliesApi";
import {
  anomalyName,
  anomalyRows,
  headerLine,
  historyLines,
  type LinkOpens,
  STATE_TONES,
  stateActions,
} from "./anomaliesView";
import { Evidence } from "./Evidence";
import { Who } from "../names/Who";
import "./Anomalies.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

// Anomalies change only when the Operator changes them; a change of ours asks again at once.
const ANOMALIES_POLL_MS = 15_000;

/** Lucide search-check: the rail's icon for this screen, and the Logbook's for Anomaly entries. */
export function SearchCheckIcon() {
  return (
    <>
      <path d="m8 11 2 2 4-4" />
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.3-4.3" />
    </>
  );
}

type TextFormProps = {
  label: string;
  submit: string;
  /** A second, optional field, such as a description. */
  more?: { label: string; initial: string };
  initial?: string;
  disabled: boolean;
  onSubmit: (text: string, more: string) => Promise<unknown>;
  onCancel: () => void;
};

/** A small form with one required field, and an optional second: New Anomaly, Close, Edit. */
function TextForm({
  label,
  submit,
  more,
  initial = "",
  disabled,
  onSubmit,
  onCancel,
}: TextFormProps) {
  const id = useId();
  const [text, setText] = useState(initial);
  const [extra, setExtra] = useState(more?.initial ?? "");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  return (
    <form
      className="anomaly-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim() === "") return;
        setSending(true);
        setProblem(null);
        onSubmit(text.trim(), extra.trim())
          .catch((error: unknown) => setProblem((error as Error).message))
          .finally(() => setSending(false));
      }}
    >
      <OnlyFor role="operator">
        <label className="field-label" htmlFor={`${id}-text`}>
          {label}
        </label>
        <input
          id={`${id}-text`}
          className="field-input"
          value={text}
          maxLength={200}
          // oxlint-disable-next-line jsx-a11y/no-autofocus -- the form opens because its button was clicked
          autoFocus
          onChange={(event) => setText(event.target.value)}
        />
        {more && (
          <>
            <label className="field-label" htmlFor={`${id}-more`}>
              {more.label}
            </label>
            <textarea
              id={`${id}-more`}
              className="field-input"
              value={extra}
              maxLength={4000}
              onChange={(event) => setExtra(event.target.value)}
            />
          </>
        )}
        <div className="form-buttons">
          <button
            type="submit"
            className="button primary small"
            disabled={disabled || sending || text.trim() === ""}
          >
            {submit}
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
      </OnlyFor>
    </form>
  );
}

/** What the evidence needs from the rest of the console. */
type EvidenceLinks = {
  /** S9's open alarms, for the Link picker. */
  openAlarms: readonly MissionAlarm[];
  onOpenTelemetry: (parameter: string, range: PlotRange, owner: MissionAddresses) => void;
  onOpenLink: (opens: LinkOpens, owner: MissionAddresses) => void;
};

type AnomalyCardProps = EvidenceLinks & {
  number: number;
  nowMs: number;
  refreshKey: string;
  lost: boolean;
  onChanged: (anomaly: Anomaly) => void;
};

/** The chosen Anomaly: its state, description, history, and the changes its state allows. */
function AnomalyCard({
  number,
  nowMs,
  refreshKey,
  lost,
  onChanged,
  openAlarms,
  onOpenTelemetry,
  onOpenLink,
}: AnomalyCardProps) {
  const addresses = useMissionAddresses();
  const retired = (spacecraftOf(useFleet(), addresses.mission)?.retiredAt ?? null) !== null;
  const poll = usePoll(anomalyUrl(addresses, number), ANOMALIES_POLL_MS, parseAnomaly, {
    refreshKey,
  });
  const [form, setForm] = useState<"close" | "edit" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const greyed = lost || isLost(poll);
  const anomaly = poll.latest;
  if (anomaly === null) {
    return (
      <section className="surface card anomaly-card" aria-busy="true">
        <div className="anomalies-skeleton">
          {[0, 1, 2].map((row) => (
            <span key={row} className="skeleton" />
          ))}
        </div>
      </section>
    );
  }
  const change = (action: Promise<Anomaly>) => {
    setProblem(null);
    action
      .then((changed) => {
        setForm(null);
        onChanged(changed);
      })
      .catch((error: unknown) => setProblem((error as Error).message));
  };
  const actions = stateActions(anomaly.state);
  return (
    <section
      className={`surface card anomaly-card${greyed ? " greyed" : ""}`}
      aria-labelledby="anomaly-title"
    >
      <div className="card-head">
        <h3 id="anomaly-title">
          <span className="anomaly-number">{anomalyName(anomaly.number)}</span> {anomaly.title}
        </h3>
        <span className={`chip ${STATE_TONES[anomaly.state]}`}>{anomaly.state}</span>
      </div>
      <p className="anomaly-spacecraft">
        <SpacecraftName spacecraft={addresses.spacecraft} />
      </p>
      {greyed && (
        <p className="anomalies-retrying" role="status">
          The ops service isn&apos;t responding. Retrying.
        </p>
      )}
      <p className={anomaly.description ? "anomaly-description" : "anomaly-description muted"}>
        {anomaly.description || "No description yet."}
      </p>
      {anomaly.resolution && (
        <p className="anomaly-resolution">
          <span className="muted">Resolution:</span> {anomaly.resolution}
        </p>
      )}
      {form === null && (
        <OnlyFor role="operator">
          <div className="anomaly-actions">
            {actions.includes("investigate") && (
              <button
                type="button"
                className="button primary small"
                disabled={greyed}
                onClick={() =>
                  change(changeAnomalyState(addresses, anomaly.number, "INVESTIGATING"))
                }
              >
                Start investigating
              </button>
            )}
            {actions.includes("close") && (
              <button
                type="button"
                className="button small"
                disabled={greyed}
                onClick={() => setForm("close")}
              >
                Close
              </button>
            )}
            {actions.includes("reopen") && (
              <button
                type="button"
                className="button small"
                disabled={greyed}
                onClick={() => change(changeAnomalyState(addresses, anomaly.number, "OPEN"))}
              >
                Reopen
              </button>
            )}
            {anomaly.state !== "CLOSED" && (
              <button
                type="button"
                className="button small"
                disabled={greyed}
                onClick={() => setForm("edit")}
              >
                Edit
              </button>
            )}
          </div>
        </OnlyFor>
      )}
      {form === "close" && (
        <TextForm
          label="Resolution"
          submit="Close Anomaly"
          disabled={greyed}
          onSubmit={(resolution) =>
            changeAnomalyState(addresses, anomaly.number, "CLOSED", resolution).then((changed) => {
              setForm(null);
              onChanged(changed);
            })
          }
          onCancel={() => setForm(null)}
        />
      )}
      {form === "edit" && (
        <TextForm
          label="Title"
          submit="Save"
          initial={anomaly.title}
          more={{ label: "Description", initial: anomaly.description }}
          disabled={greyed}
          onSubmit={(title, description) =>
            editAnomaly(addresses, anomaly.number, title, description).then((changed) => {
              setForm(null);
              onChanged(changed);
            })
          }
          onCancel={() => setForm(null)}
        />
      )}
      {problem && (
        <p className="anomaly-problem" role="alert">
          {problem}
        </p>
      )}
      <Evidence
        anomaly={anomaly}
        nowMs={nowMs}
        openAlarms={openAlarms}
        disabled={greyed}
        onChanged={onChanged}
        retired={retired}
        onOpenTelemetry={(parameter, range) => onOpenTelemetry(parameter, range, addresses)}
        onOpenLink={(opens) => onOpenLink(opens, addresses)}
      />
      <h4 className="anomaly-section">History</h4>
      <ol className="anomaly-history">
        {historyLines(anomaly, nowMs).map((line, index) => (
          <li key={index} className="mono">
            {line} <Who by={anomaly.changes[index].by} />
          </li>
        ))}
      </ol>
    </section>
  );
}

type AnomaliesProps = EvidenceLinks & {
  nowMs: number;
  /** The Anomaly to open on, as a Logbook entry or Open Anomaly asks; null opens the newest. */
  initialNumber: number | null;
};

/** S12: the Anomalies, OPEN and INVESTIGATING first, and the chosen one's card. */
export function Anomalies({
  nowMs,
  initialNumber,
  openAlarms,
  onOpenTelemetry,
  onOpenLink,
}: AnomaliesProps) {
  const addresses = useMissionAddresses();
  const [changes, setChanges] = useState(0);
  const fleet = useFleet();
  const owners = useMemo(
    () => (isLive(addresses) ? fleet.spacecraft.map(spacecraftAddresses) : [addresses]),
    [addresses, fleet.spacecraft],
  );
  const filter = useSpacecraftFilter(owners);
  const ownerOf = (mission: string) => owners.find((each) => each.mission === mission) ?? addresses;
  const list = usePoll(anomaliesUrl(shiftRecords(addresses)), ANOMALIES_POLL_MS, parseAnomalies, {
    refreshKey: String(changes),
  });
  const [chosen, setChosen] = useState<number | null>(initialNumber);
  const [opening, setOpening] = useState(false);
  const lost = isLost(list);
  const rows =
    list.latest && anomalyRows(list.latest, nowMs).filter((row) => filter.shows(row.mission));
  const shown = chosen ?? rows?.[0]?.number ?? null;
  const shownMission = list.latest?.find((each) => each.number === shown)?.mission;
  const onChanged = (anomaly: Anomaly) => {
    setChosen(anomaly.number);
    setChanges((count) => count + 1);
  };

  return (
    <section className="screen anomalies" aria-labelledby="anomalies-title">
      <header className="screen-head">
        <div>
          <h1 id="anomalies-title">Anomalies</h1>
          <p className="screen-line">
            {list.latest ? headerLine(list.latest) : "Reading the Anomalies"}
          </p>
        </div>
        <div className="actions">
          <SpacecraftFilter filter={filter} />
          <OnlyFor role="operator">
            <button
              type="button"
              className="button primary"
              disabled={lost || opening}
              onClick={() => setOpening(true)}
            >
              New Anomaly
            </button>
          </OnlyFor>
        </div>
      </header>
      <RoleReason role="operator" />
      <div className="anomalies-layout">
        <section
          className={`surface card anomaly-list${lost ? " greyed" : ""}`}
          aria-labelledby="anomaly-list-title"
        >
          <div className="card-head">
            <h3 id="anomaly-list-title">Anomalies</h3>
          </div>
          {opening && (
            <TextForm
              label={owners.length > 1 ? `Title, for ${addresses.spacecraft.name}` : "Title"}
              submit="Open Anomaly"
              more={{ label: "Description, optional", initial: "" }}
              disabled={lost}
              onSubmit={(title, description) =>
                openAnomaly(addresses, title, description).then((anomaly) => {
                  setOpening(false);
                  onChanged(anomaly);
                })
              }
              onCancel={() => setOpening(false)}
            />
          )}
          {lost && (
            <p className="anomalies-retrying" role="status">
              The ops service isn&apos;t responding. Retrying.
            </p>
          )}
          {rows === null ? (
            <div className="anomalies-skeleton" aria-busy="true">
              {[0, 1, 2].map((row) => (
                <span key={row} className="skeleton" />
              ))}
            </div>
          ) : rows.length === 0 ? (
            <p className="empty-state">
              No Anomalies. Open one from an alarm, a Logbook entry, or New Anomaly.
            </p>
          ) : (
            <ul className="anomaly-rows">
              {rows.map((row) => (
                <li key={row.number} className={row.number === shown ? "chosen" : undefined}>
                  <button
                    type="button"
                    className="anomaly-row"
                    aria-current={row.number === shown ? "true" : undefined}
                    onClick={() => setChosen(row.number)}
                  >
                    <span className="anomaly-row-head">
                      <span className="anomaly-number">{row.name}</span>
                      <span className={`chip ${row.tone}`}>{row.state}</span>
                    </span>
                    <span className="anomaly-row-title">
                      <UnbrokenDates text={row.title} />
                    </span>
                    {owners.length > 1 && (
                      <SpacecraftName spacecraft={ownerOf(row.mission).spacecraft} />
                    )}
                    <span className="mono muted anomaly-row-times">
                      <span className="unbroken">Opened {row.opened}</span>
                      <span className="unbroken">Changed {row.changed}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
        {shown !== null && shownMission !== undefined ? (
          <MissionAddressesProvider addresses={ownerOf(shownMission)}>
            <AnomalyCard
              key={shown}
              number={shown}
              nowMs={nowMs}
              refreshKey={String(changes)}
              lost={lost}
              onChanged={onChanged}
              openAlarms={openAlarms}
              onOpenTelemetry={onOpenTelemetry}
              onOpenLink={onOpenLink}
            />
          </MissionAddressesProvider>
        ) : (
          rows !== null && (
            <section className="surface card anomaly-card" aria-label="Anomaly">
              <p className="empty-state">Open an Anomaly to keep its evidence here.</p>
            </section>
          )
        )}
      </div>
    </section>
  );
}
