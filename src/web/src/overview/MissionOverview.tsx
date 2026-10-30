import type { ReactNode } from "react";

import { type GroundStation, parseElementSet } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { nextPassView, orbitView, overviewSubtitle, type OrbitView } from "./overviewView";
import "./MissionOverview.css";

// The element set changes a few times a day; its age is shown in whole hours.
const ELEMENT_SET_POLL_MS = 60_000;

const AGE_TONES: Record<"nominal" | "warning" | "alarm", string> = {
  nominal: "",
  warning: "warning",
  alarm: "alarm",
};

type MissionOverviewProps = {
  passes: Poll<PassesAnswer>;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  /** Open Orbit Tracking on its pass card, as the pass status pill does. */
  onOpenNextPass: () => void;
};

type KpiCardProps = {
  label: string;
  /** What a click opens, for the accessible name. */
  opens: string;
  chip?: ReactNode;
  value: ReactNode;
  line: ReactNode;
  greyed?: boolean;
  onOpen: () => void;
};

/** One of the top row's cards: the whole card is the button to the screen behind it. */
function KpiCard({ label, opens, chip, value, line, greyed = false, onOpen }: KpiCardProps) {
  return (
    <button
      type="button"
      className={`glass card kpi${greyed ? " greyed" : ""}`}
      onClick={onOpen}
      aria-label={`${label}. Open ${opens}`}
    >
      <span className="card-head">
        <span className="kpi-label">{label}</span>
        {chip}
      </span>
      <span className="kpi-value mono">{value}</span>
      <span className="kpi-line">{line}</span>
    </button>
  );
}

function SkeletonKpi() {
  return (
    <div className="glass card kpi skeleton-card" aria-hidden="true">
      <span className="skeleton short" />
      <span className="skeleton value" />
      <span className="skeleton line" />
    </div>
  );
}

function OrbitCard({ view, stale }: { view: OrbitView; stale: boolean }) {
  if (view.kind === "loading") {
    return (
      <div className="glass card overview-orbit skeleton-card" aria-hidden="true">
        {[0, 1, 2, 3, 4].map((row) => (
          <span key={row} className="skeleton line" />
        ))}
      </div>
    );
  }
  return (
    <section
      className={`glass card overview-orbit${stale ? " greyed" : ""}`}
      aria-labelledby="overview-orbit-title"
    >
      <div className="card-head">
        <h3 id="overview-orbit-title">Orbit</h3>
        {view.kind === "orbit" && (
          <span className={`chip ${stale ? "" : AGE_TONES[view.ageTone]}`}>{view.age}</span>
        )}
      </div>
      {view.kind === "orbit" ? (
        <dl className="overview-values">
          {view.rows.map((row) => (
            <span key={row.label} className="overview-row">
              <dt>{row.label}</dt>
              <dd className="mono">{row.value}</dd>
            </span>
          ))}
        </dl>
      ) : (
        <p className="muted">{view.text}</p>
      )}
      {stale && (
        <p className="overview-retrying">Flight Dynamics isn&apos;t responding. Retrying.</p>
      )}
    </section>
  );
}

/**
 * The Mission Overview screen (S8), where a shift starts: how BALKAN-2-SIM is and what happened
 * since yesterday. Each card has its own source, so one service down greys only its cards.
 */
export function MissionOverview({
  passes,
  stations,
  contact,
  nowMs,
  onOpenNextPass,
}: MissionOverviewProps) {
  const elementSetPoll = usePoll("/api/fd/element-set", ELEMENT_SET_POLL_MS, parseElementSet);
  const elementSet = elementSetPoll.latest;
  const nextPass = nextPassView(passes.latest, isLost(passes), nowMs, stations, {
    emulatorLost: isLost(contact),
  });

  return (
    <section className="screen overview" aria-labelledby="overview-title">
      <header className="screen-head">
        <div>
          <h1 id="overview-title">Mission Overview</h1>
          <p className="screen-line">{overviewSubtitle(elementSet)}</p>
        </div>
      </header>
      <div className="overview-kpis">
        {passes.latest === null ? (
          <SkeletonKpi />
        ) : (
          <KpiCard
            label="Next Pass"
            opens="Orbit Tracking"
            chip={
              nextPass.kind === "message" ? null : (
                <span className={`chip ${nextPass.kind === "in-progress" ? "nominal" : "info"}`}>
                  {nextPass.station}
                </span>
              )
            }
            value={nextPass.kind === "message" ? "—" : nextPass.countdown}
            line={nextPass.kind === "message" ? nextPass.text : nextPass.line}
            greyed={nextPass.kind === "message"}
            onOpen={onOpenNextPass}
          />
        )}
      </div>
      <div className="overview-cards">
        <OrbitCard view={orbitView(elementSet)} stale={isLost(elementSetPoll)} />
      </div>
    </section>
  );
}
