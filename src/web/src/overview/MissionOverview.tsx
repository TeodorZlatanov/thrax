import { type ReactNode, useMemo } from "react";

import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { type GroundStation, parseElementSet } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import { newestHousekeepingUrl, parseOnboardOffset } from "../telemetry/onboardTime";
import { telemetryView } from "../telemetry/telemetryView";
import { useCurrentValues } from "../telemetry/useCurrentValues";
import type { ActiveAlarms } from "../alarms/useAlarms";
import { HandoverCard } from "../handover/HandoverCard";
import type { GreyingContext } from "../passes/passGreying";
import { FleetCard } from "../spacecraft/FleetCard";
import { useWatchdogs, type WatchdogLine, watchdogLine } from "../spacecraft/watchdog";
import {
  fileDownlinksUrl,
  imagesUrl,
  parseFileDownlinks,
  parseImages,
} from "../payload/payloadApi";
import { fillPercent, imagesToday, sizeText } from "../payload/payloadView";
import { nextCapture } from "../payload/planView";
import { parsePlans, plansUrl } from "../payload/plansApi";
import { downlinkedToday, inProgress, nextSbandPass } from "../payload/sband";
import { useScenarioRun } from "../mission/useScenarioRun";
import { parseSafeModeStarts, safeModeEntries, safeSinceRangesUrl } from "./overviewApi";
import {
  batteryView,
  nextPassView,
  onboardView,
  orbitView,
  overviewSubtitle,
  spacecraftView,
  type OrbitView,
} from "./overviewView";
import { EventLogCard } from "./EventLogCard";
import { LastPassesCard } from "./LastPassesCard";
import { PowerCard } from "./PowerCard";
import "./MissionOverview.css";

// The element set changes a few times a day; its age is shown in whole hours.
const ELEMENT_SET_POLL_MS = 60_000;
const OFFSET_POLL_MS = 5000;
// Safe mode entries are rare, and the count only needs to be right within the minute.
const SAFE_MODE_POLL_MS = 60_000;
const IMAGES_POLL_MS = 30_000;

/** Where a card leads: S3, plotting a parameter when one is named, or Commanding (S5). */
export type OverviewTarget =
  | { screen: "telemetry"; plot: string | null }
  | { screen: "commanding" }
  | { screen: "payload" };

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
  /** Flight Dynamics' eclipses of the last 24 hours, for the power card. */
  pastEclipses: EclipsesAnswer | null;
  /** The whole fleet's active alarms, for the Fleet card. */
  alarms: ActiveAlarms;
  greying: GreyingContext;
  nowMs: number;
  /** Open Orbit Tracking on its pass card, as the pass status pill does. */
  onOpenNextPass: () => void;
  onOpen: (target: OverviewTarget) => void;
  /** Open Ground Stations on a station's card. */
  onOpenStation: (stationId: string) => void;
  /** Open the Logbook on a UTC day, or on today when null. */
  onOpenLogbook: (day: string | null) => void;
  /** Open the Logbook with a handover in its panel. */
  onReadHandover: (id: number) => void;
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
      className={`surface card kpi${greyed ? " greyed" : ""}`}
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

/** The Spacecraft card's second line: how long until its watchdog runs out. */
function WatchdogText({ line }: { line: WatchdogLine }) {
  return (
    <span className={`kpi-watchdog${line.tone === "warning" ? " warning-text" : ""}`}>
      {line.kind === "text" ? (
        `Watchdog: ${line.text}`
      ) : (
        <>
          Watchdog runs out in <span className="mono unbroken">{line.left}</span>
        </>
      )}
    </span>
  );
}

function SkeletonKpi() {
  return (
    <div className="surface card kpi skeleton-card" aria-hidden="true">
      <span className="skeleton short" />
      <span className="skeleton value" />
      <span className="skeleton line" />
    </div>
  );
}

function OrbitCard({ view, stale }: { view: OrbitView; stale: boolean }) {
  if (view.kind === "loading") {
    return (
      <div className="surface card overview-orbit skeleton-card" aria-hidden="true">
        {[0, 1, 2, 3, 4].map((row) => (
          <span key={row} className="skeleton line" />
        ))}
      </div>
    );
  }
  return (
    <section
      className={`surface card overview-orbit${stale ? " greyed" : ""}`}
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
 * The Mission Overview screen (S8), where a shift starts: how the Active spacecraft is and what happened
 * since yesterday. Each card has its own source, so one service down greys only its cards.
 */
export function MissionOverview({
  passes,
  stations,
  contact,
  pastEclipses,
  alarms,
  greying,
  nowMs,
  onOpenNextPass,
  onOpen,
  onOpenStation,
  onOpenLogbook,
  onReadHandover,
}: MissionOverviewProps) {
  const scenarioRun = useScenarioRun();
  const addresses = useMissionAddresses();
  const elementSetPoll = usePoll(
    `${addresses.flightDynamics}/element-set`,
    ELEMENT_SET_POLL_MS,
    parseElementSet,
  );
  const elementSet = elementSetPoll.latest;
  const nextPass = nextPassView(passes.latest, isLost(passes), nowMs, stations, greying);

  // The newest values as S3 and S7 have them: realtime in a pass, the archive's between passes.
  const current = useCurrentValues();
  const offsetPoll = usePoll(newestHousekeepingUrl(addresses), OFFSET_POLL_MS, parseOnboardOffset);
  const safeModePoll = usePoll(
    safeSinceRangesUrl(addresses, nowMs),
    SAFE_MODE_POLL_MS,
    parseSafeModeStarts,
  );
  const stationNames = useMemo(
    () => new Map(stations.map((station) => [station.id, station.name])),
    [stations],
  );
  const telemetry = telemetryView({
    snapshot: current.snapshot,
    yamcsLost: current.lost,
    contact: contact.latest,
    contactLost: isLost(contact),
    passes: passes.latest?.kind === "passes" ? passes.latest.passes : [],
    stationNames,
    nowMs,
  });
  const values = telemetry.kind === "values" ? telemetry : null;
  const snapshot = values?.snapshot ?? {};
  const greyed = values === null || !values.receiving || values.paused;
  const yamcsTrouble = telemetry.kind === "unreachable" || (values?.paused ?? false);
  const noTelemetry = telemetry.kind === "no-telemetry";
  const spacecraft = spacecraftView(
    snapshot,
    safeModePoll.latest === null ? null : safeModeEntries(safeModePoll.latest, nowMs),
  );
  const watchdogOf = useWatchdogs(scenarioRun === null, addresses.mission);
  const watchdog =
    scenarioRun === null
      ? watchdogLine(watchdogOf(addresses.mission), spacecraft.mode, nowMs)
      : null;
  const battery = batteryView(snapshot);
  const onboard = onboardView(snapshot, offsetPoll.latest);
  const imagesPoll = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  const downlinksPoll = usePoll(fileDownlinksUrl(addresses), IMAGES_POLL_MS, parseFileDownlinks, {
    refreshKey: addresses.mission,
  });
  const plansPoll = usePoll(plansUrl(addresses), IMAGES_POLL_MS, parsePlans, {
    refreshKey: addresses.mission,
  });
  const nextSband = nextSbandPass(passes.latest, stations, nowMs);
  const sbandLine = [
    downlinksPoll.latest === null ? null : `${inProgress(downlinksPoll.latest)} in progress`,
    nextSband === null
      ? "no S-band Pass in 24 h"
      : nextSband.now
        ? `S-band Pass now · ${nextSband.station}`
        : `next ${nextSband.station} ${nextSband.countdown}`,
  ]
    .filter(Boolean)
    .join(" · ");
  const fill =
    typeof snapshot.PAYLOAD_FILL_PCT?.value === "number" ? snapshot.PAYLOAD_FILL_PCT.value : null;
  const imager = snapshot.IMAGER_STATE?.value;
  const today =
    imagesPoll.latest === null
      ? "Images today unknown"
      : `${imagesToday(imagesPoll.latest, nowMs)} Images today`;
  const telemetryLine = (line: string) =>
    noTelemetry ? "No Telemetry yet" : yamcsTrouble ? "Yamcs isn't responding. Retrying." : line;

  return (
    <section className="screen overview" aria-labelledby="overview-title">
      <header className="screen-head">
        <div>
          <h1 id="overview-title">Mission Overview</h1>
          <p className="screen-line">{overviewSubtitle(elementSet, addresses.spacecraft.name)}</p>
        </div>
      </header>
      {scenarioRun === null && <HandoverCard nowMs={nowMs} onRead={onReadHandover} />}
      <div className="overview-columns">
        <div className="overview-column">
          <div className="overview-kpis">
            {telemetry.kind === "loading" ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="Spacecraft"
                opens="Telemetry"
                chip={
                  spacecraft.adcsMode && (
                    <span className={`chip ${greyed ? "" : spacecraft.adcsTone}`}>
                      {spacecraft.adcsMode}
                    </span>
                  )
                }
                value={
                  <span className={greyed || !spacecraft.mode ? "" : `mode-${spacecraft.modeTone}`}>
                    {spacecraft.mode ?? "—"}
                  </span>
                }
                line={
                  <>
                    {telemetryLine(
                      `Safe mode entries seen in 30 days: ${spacecraft.safeModeEntries ?? "—"}`,
                    )}
                    {watchdog && <WatchdogText line={watchdog} />}
                  </>
                }
                greyed={greyed}
                onOpen={() => onOpen({ screen: "telemetry", plot: null })}
              />
            )}
            {passes.latest === null ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="Next Pass"
                opens="Orbit Tracking"
                chip={
                  nextPass.kind === "message" ? null : (
                    <span
                      className={`chip ${nextPass.kind === "in-progress" ? "nominal" : "info"}`}
                    >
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
            {telemetry.kind === "loading" ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="Battery"
                opens="Telemetry"
                chip={
                  battery.flow && (
                    <span
                      className={`chip ${greyed ? "" : battery.flow === "CHARGING" ? "nominal" : "warning"}`}
                    >
                      {battery.flow}
                    </span>
                  )
                }
                value={
                  battery.stateOfCharge === null ? (
                    "—"
                  ) : (
                    <>
                      {battery.stateOfCharge}
                      <small>%</small>
                    </>
                  )
                }
                line={telemetryLine("State of charge")}
                greyed={greyed}
                onOpen={() => onOpen({ screen: "telemetry", plot: "BAT_SOC" })}
              />
            )}
            {telemetry.kind === "loading" ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="Onboard"
                opens="Commanding"
                value={
                  onboard.storeFill === null ? (
                    "—"
                  ) : (
                    <>
                      {onboard.storeFill}
                      <small>% store</small>
                    </>
                  )
                }
                line={telemetryLine(onboard.line)}
                greyed={greyed}
                onOpen={() => onOpen({ screen: "commanding" })}
              />
            )}
            {!addresses.spacecraft.hasImager ? (
              <KpiCard
                label="Payload"
                opens="Payload"
                value="None"
                line="It carries no imager"
                greyed={false}
                onOpen={() => onOpen({ screen: "payload" })}
              />
            ) : telemetry.kind === "loading" ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="Payload"
                opens="Payload"
                chip={
                  imager === undefined ? undefined : <span className="chip">{String(imager)}</span>
                }
                value={
                  fill === null ? (
                    "—"
                  ) : (
                    <>
                      {fillPercent(fill)}
                      <small>% Payload Store</small>
                    </>
                  )
                }
                line={telemetryLine(
                  [today, nextCapture(plansPoll.latest, nowMs)].filter(Boolean).join(" · "),
                )}
                greyed={greyed}
                onOpen={() => onOpen({ screen: "payload" })}
              />
            )}
            {downlinksPoll.latest === null && !isLost(downlinksPoll) ? (
              <SkeletonKpi />
            ) : (
              <KpiCard
                label="S-band"
                opens="Payload"
                value={
                  downlinksPoll.latest === null ? (
                    "—"
                  ) : (
                    <>
                      {sizeText(downlinkedToday(downlinksPoll.latest, nowMs))}
                      <small> downlinked today</small>
                    </>
                  )
                }
                line={isLost(downlinksPoll) ? "Yamcs isn't responding. Retrying." : sbandLine}
                greyed={isLost(downlinksPoll)}
                onOpen={() => onOpen({ screen: "payload" })}
              />
            )}
          </div>
          <PowerCard pastEclipses={pastEclipses} nowMs={nowMs} />
          <LastPassesCard nextPass={nextPass} nowMs={nowMs} onOpenStation={onOpenStation} />
        </div>
        <div className="overview-column">
          <FleetCard alarms={alarms} stations={stations} nowMs={nowMs} />
          <EventLogCard onOpenLogbook={onOpenLogbook} />
          <OrbitCard view={orbitView(elementSet)} stale={isLost(elementSetPoll)} />
        </div>
      </div>
    </section>
  );
}
