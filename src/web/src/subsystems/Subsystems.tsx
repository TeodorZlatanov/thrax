import { useMemo } from "react";

import { NotesButton } from "../notes/NotesButton";
import { ApertureIcon } from "../payload/Payload";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { parsePassLog, passLogUrl } from "../stations/passLogApi";
import { type Contact, primeStationName } from "../telemetry/contactApi";
import { newestHousekeepingUrl, parseOnboardOffset } from "../telemetry/onboardTime";
import { BATCH_GET_BODY } from "../telemetry/parameters";
import { savePlotParameter } from "../telemetry/plotParameter";
import { formatUtcTime, telemetryView } from "../telemetry/telemetryView";
import { useArchivedValues } from "../telemetry/useArchivedValues";
import { batchGetUrl, parseBatchGet } from "../telemetry/yamcsApi";
import {
  type CardTarget,
  type SubsystemCard,
  type SubsystemChip,
  type SubsystemId,
  sparklinePaths,
  subsystemCards,
} from "./subsystemsView";
import { SPARKLINE_BUCKETS, SPARKLINE_WINDOW_MS, useSparklines } from "./useSparklines";
import "./Subsystems.css";

const VALUES_POLL_MS = 1000;
const OFFSET_POLL_MS = 5000;
// A Pass is logged only at its LOS, so a slow poll is enough.
const PASS_LOG_POLL_MS = 30_000;
const SPARKLINE_WIDTH = 300;
const SPARKLINE_HEIGHT = 46;

type SubsystemsProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  onOpen: (target: CardTarget) => void;
};

const CHIP_CLASS: Record<SubsystemChip, string> = {
  NOMINAL: "nominal",
  WARN: "warning",
  ALARM: "alarm",
};

// The design brief's icons: Lucide battery, orbit, cpu, radio, thermometer and aperture.
const ICONS: Record<SubsystemId, React.ReactNode> = {
  EPS: (
    <>
      <rect x="2" y="7" width="16" height="10" rx="2" />
      <path d="M22 11v2" />
    </>
  ),
  ADCS: (
    <>
      <path d="M20.341 6.484A10 10 0 0 1 10.266 21.85" />
      <path d="M3.659 17.516A10 10 0 0 1 13.74 2.152" />
      <circle cx="12" cy="12" r="3" />
      <circle cx="19" cy="5" r="2" />
      <circle cx="5" cy="19" r="2" />
    </>
  ),
  OBC: <CpuIcon />,
  COMMS: (
    <>
      <path d="M4.9 19.1C1 15.2 1 8.8 4.9 4.9" />
      <path d="M7.8 16.2c-2.3-2.3-2.3-6.1 0-8.5" />
      <circle cx="12" cy="12" r="2" />
      <path d="M16.2 7.8c2.3 2.3 2.3 6.1 0 8.5" />
      <path d="M19.1 4.9C23 8.8 23 15.1 19.1 19" />
    </>
  ),
  TCS: <path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z" />,
  PAYLOAD: <ApertureIcon />,
};

const OPENS: Record<CardTarget["screen"], string> = {
  telemetry: "Telemetry",
  "ground-stations": "Ground Stations",
  payload: "Payload",
};

/** Lucide cpu: the OBC card's icon, and the rail's for this screen. */
export function CpuIcon() {
  return (
    <>
      <rect x="4" y="4" width="16" height="16" rx="2" />
      <rect x="9" y="9" width="6" height="6" rx="1" />
      <path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2" />
    </>
  );
}

function headerLine(packetMs: number | null, contact: Contact | null): string | null {
  if (packetMs === null) return null;
  const via = contact
    ? (primeStationName(contact) ?? contact.last_frame?.station_name ?? null)
    : null;
  return `Packet ${formatUtcTime(packetMs)}${via ? ` via ${via.toUpperCase()}` : ""}`;
}

type CardProps = {
  card: SubsystemCard;
  greyed: boolean;
  spark: { line: string; area: string } | null;
  onOpen: (target: CardTarget) => void;
};

function Card({ card, greyed, spark, onOpen }: CardProps) {
  const tone = card.chip && !greyed ? CHIP_CLASS[card.chip] : "inactive";
  const opens = OPENS[card.target.screen];
  return (
    <button
      type="button"
      className={`glass card subsystem${greyed ? " greyed" : ""}`}
      onClick={() => onOpen(card.target)}
      aria-label={`${card.id}, ${card.what}${card.chip ? `, ${card.chip}` : ""}. Open ${opens}`}
    >
      <span className="subsystem-head">
        <span className="icon-tile" aria-hidden="true">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {ICONS[card.id]}
          </svg>
        </span>
        <span className="subsystem-title">
          <span className="subsystem-name">{card.id}</span>
          <small>{card.what}</small>
        </span>
        {card.chip && (
          <span className={`chip ${greyed ? "" : CHIP_CLASS[card.chip]}`}>{card.chip}</span>
        )}
      </span>
      <dl className="subsystem-values">
        {card.rows.map((row) => (
          <span key={row.label} className="subsystem-row">
            <dt>{row.label}</dt>
            <dd className={row.value === null ? "muted" : "mono"}>{row.value ?? "No data"}</dd>
          </span>
        ))}
      </dl>
      <svg
        className={`sparkline ${tone}`}
        viewBox={`0 0 ${SPARKLINE_WIDTH} ${SPARKLINE_HEIGHT}`}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {spark && <path className="area" d={spark.area} />}
        {spark && <path className="line" d={spark.line} />}
      </svg>
      <span className="progress-bar" aria-hidden="true">
        {card.progress !== null && <i style={{ width: `${card.progress * 100}%` }} />}
      </span>
    </button>
  );
}

function SkeletonCard() {
  return (
    <div className="glass card subsystem skeleton-card" aria-hidden="true">
      <span className="subsystem-head">
        <span className="skeleton tile" />
        <span className="skeleton name" />
      </span>
      {[0, 1, 2, 3].map((row) => (
        <span key={row} className="skeleton line" />
      ))}
      <span className="skeleton spark" />
    </div>
  );
}

/**
 * The Subsystems screen (S7): each subsystem's health at a glance, from the newest Housekeeping.
 * Values grey between passes, as on S3. A card opens S3 plotting its main parameter, or S4.
 */
export function Subsystems({ passes, stations, contact, nowMs, onOpen }: SubsystemsProps) {
  const addresses = useMissionAddresses();
  const yamcs = usePoll(batchGetUrl(addresses), VALUES_POLL_MS, parseBatchGet, {
    postJson: BATCH_GET_BODY,
  });
  const offsetPoll = usePoll(newestHousekeepingUrl(addresses), OFFSET_POLL_MS, parseOnboardOffset);
  // The last Pass for the radio's margin, and the last S-band Pass among the last ten.
  const passLog = usePoll(`${passLogUrl(addresses)}?limit=10`, PASS_LOG_POLL_MS, parsePassLog);
  const realtimeEmpty = yamcs.latest !== null && Object.keys(yamcs.latest).length === 0;
  const archived = useArchivedValues(realtimeEmpty);
  const archivedAny = archived !== null && Object.keys(archived).length > 0;
  const stationNames = useMemo(
    () => new Map(stations.map((station) => [station.id, station.name])),
    [stations],
  );
  const knownContact = isLost(contact) ? null : contact.latest;
  const view = telemetryView({
    snapshot: realtimeEmpty && archivedAny ? archived : yamcs.latest,
    yamcsLost: isLost(yamcs),
    contact: contact.latest,
    contactLost: isLost(contact),
    passes: passes?.kind === "passes" ? passes.passes : [],
    stationNames,
    nowMs,
  });
  const values = view.kind === "values" ? view : null;
  const greyed = values === null || !values.receiving || values.paused;
  const paused = view.kind === "unreachable" || (values?.paused ?? false);
  const cards = subsystemCards(
    values?.snapshot ?? {},
    offsetPoll.latest,
    knownContact,
    passLog.latest?.[0] ?? null,
    passLog.latest?.find((each) => typeof each.best_sband_margin_db === "number") ?? null,
  );
  const sparklines = useSparklines(
    cards.map((card) => card.sparkline),
    nowMs,
  );

  let line: string;
  if (view.kind === "loading") line = "Connecting to Yamcs";
  else if (view.kind === "unreachable") line = "Telemetry paused";
  else if (view.kind === "no-telemetry") {
    line = view.nextAos
      ? `No Telemetry yet. Next AOS ${view.nextAos}.`
      : "No Telemetry yet. No pass is predicted.";
  } else line = headerLine(view.packetMs, knownContact) ?? "";

  const open = (target: CardTarget) => {
    if (target.screen === "telemetry") savePlotParameter(target.plot);
    onOpen(target);
  };

  return (
    <section className="screen subsystems" aria-labelledby="subsystems-title">
      <header className="screen-head">
        <div>
          <h1 id="subsystems-title">Subsystems</h1>
          <p className={values?.receiving ? "screen-line receiving" : "screen-line"}>
            {values?.receiving && <span className="status-dot nominal" aria-hidden="true" />}
            <span>{line}</span>
          </p>
        </div>
        <div className="actions">
          <NotesButton screen="subsystems" className="screen-notes-button" />
        </div>
      </header>
      {paused && (
        <p className="subsystems-paused" role="status">
          Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      <div className="subsystem-grid">
        {view.kind === "loading"
          ? cards.map((card) => <SkeletonCard key={card.id} />)
          : cards.map((card) => {
              const samples = sparklines?.series[card.sparkline];
              const spark =
                samples && sparklines
                  ? sparklinePaths(samples, {
                      startMs: sparklines.endMs - SPARKLINE_WINDOW_MS,
                      endMs: sparklines.endMs,
                      bucketMs: SPARKLINE_WINDOW_MS / SPARKLINE_BUCKETS,
                      width: SPARKLINE_WIDTH,
                      height: SPARKLINE_HEIGHT,
                    })
                  : null;
              return <Card key={card.id} card={card} greyed={greyed} spark={spark} onOpen={open} />;
            })}
      </div>
    </section>
  );
}
