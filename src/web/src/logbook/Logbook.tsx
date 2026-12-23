import { useId, useMemo, useState } from "react";

import { SirenIcon } from "../alarms/Alarms";
import { DatePicker } from "../controls/DatePicker";
import type { ActiveAlarms } from "../alarms/useAlarms";
import { SearchCheckIcon } from "../anomalies/Anomalies";
import { HandoverPanel, type HandoverShown } from "../handover/HandoverPanel";
import { anomalyFromEntry } from "../anomalies/anomaliesView";
import { OpenAnomalyButton } from "../anomalies/OpenAnomalyButton";
import { ListChecksIcon } from "../procedures/Procedures";
import { isLost, usePoll } from "../polling/usePoll";
import {
  addNote,
  type EntryKind,
  type LogbookEntry,
  logbookDayUrl,
  parseLogbook,
} from "./logbookApi";
import {
  correctionStart,
  emptyDayText,
  type EntryTarget,
  entryRows,
  KIND_FILTERS,
  utcDay,
} from "./logbookView";
import { Who } from "../names/Who";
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
import { useScenarioRun } from "../mission/useScenarioRun";
import "./Logbook.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

// New entries are written within seconds of what they record, so a few seconds' poll is enough.
const LOGBOOK_POLL_MS = 5000;

/** Lucide notebook-pen: the rail's icon for this screen. */
export function NotebookPenIcon() {
  return (
    <>
      <path d="M13.4 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7.4" />
      <path d="M2 6h4M2 10h4M2 14h4M2 18h4" />
      <path d="M21.378 5.626a1 1 0 1 0-3.004-3.004l-5.01 5.012a2 2 0 0 0-.506.854l-.837 2.87a.5.5 0 0 0 .62.62l2.87-.837a2 2 0 0 0 .854-.506z" />
    </>
  );
}

// The design brief's kind icons, from Lucide.
const KIND_ICONS: Record<EntryKind, React.ReactNode> = {
  pass: (
    <>
      <path d="M4.9 16.1C1 12.2 1 5.8 4.9 1.9M7.8 4.7a6.14 6.14 0 0 0-.8 7.5" />
      <circle cx="12" cy="9" r="2" />
      <path d="M16.2 4.8c2 2 2.26 5.11.8 7.47M19.1 1.9a9.96 9.96 0 0 1 0 14.1M9.5 18h5M8 22l4-11 4 11" />
    </>
  ),
  command: <path d="m4 17 6-6-6-6M12 19h8" />,
  mode: (
    <>
      <circle cx="15" cy="12" r="3" />
      <rect width="20" height="14" x="2" y="5" rx="7" />
    </>
  ),
  alarm: <SirenIcon />,
  procedure: <ListChecksIcon />,
  anomaly: <SearchCheckIcon />,
  // Lucide handshake.
  handover: (
    <>
      <path d="m11 17 2 2a1 1 0 1 0 3-3" />
      <path d="m14 14 2.5 2.5a1 1 0 1 0 3-3l-3.88-3.88a3 3 0 0 0-4.24 0l-.88.88a1 1 0 1 1-3-3l2.81-2.81a5.79 5.79 0 0 1 7.06-.87l.47.28a2 2 0 0 0 1.42.25L21 4" />
      <path d="m21 3 1 11h-2" />
      <path d="M3 3 2 14l6.5 6.5a1 1 0 1 0 3-3" />
      <path d="M3 4h8" />
    </>
  ),
  note: (
    <>
      <path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z" />
      <path d="m15 5 4 4" />
    </>
  ),
};

/** A kind's icon tile, as the event log draws it; an alarm's tile takes its level's colour. */
export function KindIcon({ kind, tone }: { kind: EntryKind; tone: "alarm" | "warning" | null }) {
  return (
    <span
      className={tone ? `icon-tile logbook-icon ${tone}` : "icon-tile logbook-icon"}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {KIND_ICONS[kind]}
      </svg>
    </span>
  );
}

type LogbookProps = {
  nowMs: number;
  /** The UTC day to open on, `YYYY-MM-DD`; null opens today. */
  initialDay: string | null;
  /** Open the screen an entry is about; a handover opens here, in the panel. */
  onOpen: (
    target: Exclude<NonNullable<EntryTarget>, { screen: "handover" }>,
    owner: MissionAddresses,
  ) => void;
  /** S9's active alarms, the handover draft's open alarms; null until Yamcs has answered. */
  alarms: ActiveAlarms;
  /** A handover to open in the panel first, as S8's handover card asks; null opens none. */
  initialHandover: number | null;
  /** The spacecraft whose entries it opens on, by mission; null shows every one's. */
  initialMission?: string | null;
  /** Open S12 on an Anomaly just opened from an entry. */
  onOpenAnomaly: (number: number) => void;
};

const OPENS: Record<NonNullable<EntryTarget>["screen"], string> = {
  "ground-stations": "Open in Ground Stations",
  commanding: "Open in Commanding",
  telemetry: "Plot in Telemetry",
  alarms: "Open in Alarms",
  procedures: "Open in Procedures",
  anomalies: "Open in Anomalies",
  handover: "Read the handover",
};

/**
 * The Logbook screen (S11): the mission's record, newest first, for one UTC day. Notes are written
 * here and never changed; a mistake is put right by a correction note.
 */
export function Logbook({
  nowMs,
  initialDay,
  onOpen,
  onOpenAnomaly,
  alarms,
  initialHandover,
  initialMission = null,
}: LogbookProps) {
  const addresses = useMissionAddresses();
  const fleet = useFleet();
  const records = shiftRecords(addresses);
  // Retired ones too: their entries stay in the shift's Logbook.
  const owners = useMemo(
    () => (isLive(addresses) ? fleet.spacecraft.map(spacecraftAddresses) : [addresses]),
    [addresses, fleet.spacecraft],
  );
  const filter = useSpacecraftFilter(owners, initialMission);
  const ownerOf = (mission: string) => owners.find((each) => each.mission === mission) ?? addresses;
  // A retired spacecraft has no screens to open, only its records, and those don't change.
  const isRetired = (mission: string) => (spacecraftOf(fleet, mission)?.retiredAt ?? null) !== null;
  const canOpen = (target: NonNullable<EntryTarget>, mission: string) =>
    ["ground-stations", "anomalies", "handover"].includes(target.screen) || !isRetired(mission);
  const scenarioRun = useScenarioRun();
  const composerId = useId();
  const today = utcDay(nowMs);
  const [chosenDay, setChosenDay] = useState<string | null>(initialDay);
  const day = chosenDay ?? today;
  const [kinds, setKinds] = useState<EntryKind[]>([]);
  const [saved, setSaved] = useState(0);
  const poll = usePoll(logbookDayUrl(records, day, kinds), LOGBOOK_POLL_MS, parseLogbook, {
    refreshKey: String(saved),
  });
  const lost = isLost(poll);
  const [text, setText] = useState("");
  const [corrects, setCorrects] = useState<LogbookEntry | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [handover, setHandover] = useState<HandoverShown | null>(
    initialHandover === null ? null : { kind: "signed", id: initialHandover },
  );
  const entries = (poll.latest ?? []).filter((entry) => filter.shows(entry.mission));
  const rows = entryRows(entries);

  const save = async () => {
    setSaving(true);
    setProblem(null);
    try {
      // A correction goes with the note it puts right, whichever spacecraft is active.
      const owner = corrects ? { mission: corrects.mission } : addresses;
      await addNote(owner, text.trim(), corrects?.id ?? null);
      setText("");
      setCorrects(null);
      setChosenDay(null);
      setSaved((count) => count + 1);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn't save the note. Try again.");
    } finally {
      setSaving(false);
    }
  };

  const toggle = (kind: EntryKind) =>
    setKinds((current) =>
      current.includes(kind) ? current.filter((each) => each !== kind) : [...current, kind],
    );

  return (
    <section className="screen logbook" aria-labelledby="logbook-title">
      <header className="screen-head">
        <div>
          <h1 id="logbook-title">Logbook</h1>
          <p className="screen-line">
            Every Pass, Command, alarm, mode change and Procedure run, and your notes
          </p>
        </div>
        {/* A shift hands over the Live Mission; a run ends in its debrief instead. */}
        {scenarioRun === null && (
          <div className="actions">
            <OnlyFor role="operator">
              <button
                type="button"
                className="button primary"
                disabled={lost}
                aria-haspopup="dialog"
                onClick={() => setHandover({ kind: "draft" })}
              >
                Hand over
              </button>
            </OnlyFor>
          </div>
        )}
      </header>
      <RoleReason role="operator" />
      <HandoverPanel
        shown={handover}
        nowMs={nowMs}
        alarms={alarms}
        onClose={() => setHandover(null)}
        onSigned={(signed) => {
          setHandover({ kind: "signed", id: signed.id });
          setChosenDay(null);
          setSaved((count) => count + 1);
        }}
      />

      <form
        className="surface card note-composer"
        onSubmit={(event) => {
          event.preventDefault();
          if (text.trim() !== "" && !saving && !lost) void save();
        }}
      >
        <OnlyFor role="operator">
          <label htmlFor={composerId} className="field-label">
            {corrects
              ? correctionStart(corrects).replace(/: $/, "")
              : owners.length > 1
                ? `Note on ${addresses.spacecraft.name}`
                : "Note"}
          </label>
          <textarea
            id={composerId}
            className="field-input note-text"
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="What did you see, and what did you do about it?"
          />
          {problem && <p className="field-problem">{problem}</p>}
          <div className="form-buttons">
            <button
              type="submit"
              className="button primary"
              disabled={text.trim() === "" || saving || lost}
            >
              {corrects ? "Add correction" : "Add note"}
            </button>
            {corrects && (
              <button
                type="button"
                className="button"
                onClick={() => {
                  setCorrects(null);
                  setText("");
                }}
              >
                Cancel
              </button>
            )}
          </div>
        </OnlyFor>
      </form>

      <div className="logbook-filters">
        <div className="kind-filters" role="group" aria-label="Kinds">
          {KIND_FILTERS.map((filter) => (
            <button
              key={filter.kind}
              type="button"
              className={`chip toggle${kinds.includes(filter.kind) ? " info" : ""}`}
              aria-pressed={kinds.includes(filter.kind)}
              onClick={() => toggle(filter.kind)}
            >
              {filter.label}
            </button>
          ))}
        </div>
        <SpacecraftFilter filter={filter} />
        <DatePicker
          label="Day (UTC)"
          value={day}
          today={today}
          max={today}
          onChange={setChosenDay}
        />
      </div>

      <section
        className={`surface card logbook-entries${lost ? " greyed" : ""}`}
        aria-label="Entries"
      >
        {poll.latest === null && !lost && (
          <div className="skeleton-card" aria-hidden="true">
            {[0, 1, 2, 3].map((row) => (
              <span key={row} className="skeleton line" />
            ))}
          </div>
        )}
        {poll.latest !== null && rows.length === 0 && (
          <p className="muted logbook-empty">{emptyDayText(day)}</p>
        )}
        {rows.length > 0 && (
          <ol className="logbook-list">
            {rows.map((row) => {
              const entry = entries.find((each) => each.id === row.id);
              return (
                <li key={row.id} className={`logbook-entry ${row.kind}`}>
                  <time className="mono muted" dateTime={entry?.at}>
                    {row.time}
                  </time>
                  <KindIcon kind={row.kind} tone={row.tone} />
                  <div className="logbook-line">
                    <p>
                      {owners.length > 1 && (
                        <SpacecraftName spacecraft={ownerOf(row.mission).spacecraft} />
                      )}{" "}
                      {row.text}
                    </p>
                    {row.correction && <small className="muted">{row.correction}</small>}
                    <Who by={entry?.by} />
                  </div>
                  {row.target && canOpen(row.target, row.mission) && (
                    <button
                      type="button"
                      className="text-link logbook-open"
                      onClick={() => {
                        const target = row.target;
                        if (!target) return;
                        if (target.screen === "handover")
                          setHandover({ kind: "signed", id: target.id });
                        else onOpen(target, ownerOf(row.mission));
                      }}
                    >
                      {OPENS[row.target.screen]}
                    </button>
                  )}
                  {/* A note is the Operator's own words, and an Anomaly entry is one already. */}
                  {row.kind !== "note" &&
                    row.kind !== "anomaly" &&
                    entry &&
                    !isRetired(row.mission) && (
                      <MissionAddressesProvider addresses={ownerOf(row.mission)}>
                        <OpenAnomalyButton
                          start={() => anomalyFromEntry(entry, nowMs)}
                          subject={row.text}
                          disabled={lost}
                          onOpened={onOpenAnomaly}
                        />
                      </MissionAddressesProvider>
                    )}
                  {row.kind === "note" && entry && !isRetired(row.mission) && (
                    <OnlyFor role="operator">
                      <button
                        type="button"
                        className="button small row-action"
                        disabled={lost}
                        onClick={() => {
                          setCorrects(entry);
                          setText(correctionStart(entry));
                          document.getElementById(composerId)?.focus();
                        }}
                      >
                        Correct
                      </button>
                    </OnlyFor>
                  )}
                </li>
              );
            })}
          </ol>
        )}
        {lost && (
          <p className="logbook-retrying">The ops service isn&apos;t responding. Retrying.</p>
        )}
      </section>
    </section>
  );
}
