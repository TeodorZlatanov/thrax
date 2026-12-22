import { useEffect, useRef } from "react";

import { NotesButton } from "../notes/NotesButton";
import type { SpacecraftIdentity } from "../mission/fleetApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import type { StationsLoad } from "../orbit/useStations";
import { SCREEN_PATHS } from "../shell/screens";
import {
  type CardLinkView,
  groundStationsView,
  type MaintenanceLineView,
  type NextPassView,
  primeChangeNotice,
  skyPlotPassIds,
  type StationCardView,
} from "./groundStationsView";
import "./GroundStations.css";
import { SkyPlot } from "./SkyPlot";
import { showStationCard, stationCardId } from "./stationCard";
import { STATION_STATUS_TONES, type StationStatusKind } from "./stationStatus";
import { useSkyPaths } from "./useSkyPaths";
import { ConflictsCard } from "./ConflictsCard";
import type { StationConflict } from "./conflictsApi";
import { SpacecraftName } from "../mission/SpacecraftName";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { GreyingContext } from "../passes/passGreying";

const SKELETON_CARDS = 6;

type GroundStationsProps = {
  passes: Poll<PassesAnswer>;
  stationsLoad: StationsLoad;
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  /** A station whose card should take focus once it is shown, from Orbit Tracking's station card. */
  focusStationId: string | null;
  onStationFocused: () => void;
  onShowOnGlobe: (stationId: string) => void;
  onPrimeChange: (text: string) => void;
  greying: GreyingContext;
  conflicts: Poll<StationConflict[]>;
  /** A Station conflict to bring into view, from a Pass it is marked on. */
  conflictWanted: string | null;
  onConflictShown: () => void;
  onConflictChosen: () => void;
  /** Open the Pass Scheduler, which plans every conflict at once. */
  onPlanAll: () => void;
};

/** The mock's dish icon, the Lucide `satellite-dish`. */
function DishIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 10a7.3 7.3 0 0 0 10 10Z" />
      <path d="m9 15 3-3" />
      <path d="M17 13a6 6 0 0 0-6-6" />
      <path d="M21 13A10 10 0 0 0 11 3" />
    </svg>
  );
}

function NextPassRows({ nextPass, paused }: { nextPass: NextPassView; paused: boolean }) {
  const greyed = paused ? "greyed" : undefined;
  return (
    <>
      {nextPass.greyed !== null && <dd className="greyed-pass">{nextPass.greyed}</dd>}
      {nextPass.kind === "pass" ? (
        <>
          <dt className={greyed}>Next AOS</dt>
          <dd className={paused ? "mono greyed" : "mono"}>
            {nextPass.aos} · {nextPass.countdown}
          </dd>
          <dt className={greyed}>Max elevation</dt>
          <dd className={paused ? "mono greyed" : "mono"}>{nextPass.maxElevation}</dd>
        </>
      ) : (
        <>
          <dt className={greyed}>Next pass</dt>
          <dd className={greyed}>{nextPass.text}</dd>
        </>
      )}
      {paused && <dd className="predictions-paused">Predictions paused</dd>}
    </>
  );
}

/** The live link during contact, its short values two to a line. */
function LiveLink({ link }: { link: CardLinkView & { kind: "live" } }) {
  const marginChip =
    link.marginState === "alarm" ? "ALARM" : link.marginState === "warn" ? "WARN" : null;
  return (
    <dl className="station-values live-link">
      <dt>Elevation</dt>
      <dd className="mono">{link.elevation}</dd>
      <dt>Range</dt>
      <dd className="mono">{link.range}</dd>
      <dt>Range rate</dt>
      <dd className="mono">{link.rangeRate}</dd>
      <dt>Doppler shift</dt>
      <dd className="mono">{link.dopplerShift}</dd>
      <dt>Link margin</dt>
      <dd className={`mono margin ${link.marginState}`}>
        {link.linkMargin}
        {marginChip && (
          <span className={`chip ${link.marginState === "alarm" ? "alarm" : "warning"}`}>
            {marginChip}
          </span>
        )}
      </dd>
      <dt>Eb/N0</dt>
      <dd className="mono">{link.ebN0}</dd>
      <dt>Frames</dt>
      <dd className="mono wide">{link.frames}</dd>
      {link.uplink && (
        <>
          <dt>Uplink margin</dt>
          <dd className={`mono margin ${link.uplink.marginState}`}>{link.uplink.linkMargin}</dd>
          <dt>Command Frames</dt>
          <dd className="mono">{link.uplink.commandFrames}</dd>
        </>
      )}
      {link.sband.kind === "heard" ? (
        <>
          <dt>S-band margin</dt>
          <dd className={`mono margin wide ${link.sband.marginState}`}>{link.sband.linkMargin}</dd>
          <dt>S-band Frames</dt>
          <dd className="mono wide">{link.sband.frames}</dd>
        </>
      ) : (
        <>
          <dt>S-band</dt>
          <dd className="wide">{link.sband.text}</dd>
        </>
      )}
    </dl>
  );
}

function StatusChip({ status }: { status: StationStatusKind }) {
  if (status === "unknown") return null;
  return <span className={`chip ${STATION_STATUS_TONES[status]}`}>{status.toUpperCase()}</span>;
}

function MaintenanceLine({ line }: { line: MaintenanceLineView }) {
  return (
    <dl className="maintenance-line">
      <dt>Maintenance</dt>
      {line.kind === "none" ? (
        <dd className="none">{line.text}</dd>
      ) : (
        line.windows.map((window) => (
          <dd key={window.when} className={window.running ? "running" : undefined}>
            <span className="mono">{window.when}</span>
            <span className="reason">{window.reason}</span>
          </dd>
        ))
      )}
    </dl>
  );
}

function GroundStationCard({
  card,
  emulatorLost,
  serves,
  onShowOnGlobe,
}: {
  card: StationCardView;
  emulatorLost: boolean;
  /** The spacecraft it serves now; null when it is free, and while one spacecraft flies. */
  serves: Pick<SpacecraftIdentity, "name" | "colour"> | null;
  onShowOnGlobe: (stationId: string) => void;
}) {
  const nameId = `${stationCardId(card.stationId)}-name`;
  return (
    <article
      id={stationCardId(card.stationId)}
      className="surface card station"
      aria-labelledby={nameId}
      tabIndex={-1}
    >
      <div className="station-head">
        <div className="icon-tile">
          <DishIcon />
        </div>
        <div className="station-title">
          <h2 id={nameId}>{card.name}</h2>
          <small>
            <span className="mono">{card.location}</span>
            {card.receiveOnly && " · Receive only"}
          </small>
        </div>
        <div className="station-chips">
          {card.prime && <span className="chip info">PRIME</span>}
          {card.uplink && <span className="chip info">UPLINK</span>}
          {card.sband && <span className="chip">S-BAND</span>}
          <StatusChip status={card.status} />
        </div>
      </div>
      {card.outage && <p className="station-offline">{card.outage}</p>}
      {emulatorLost && (
        <p className="station-offline">
          The Ground Station Emulator isn&apos;t responding. Retrying.
        </p>
      )}
      <div className="station-body">
        <SkyPlot view={card.skyPlot} />
        <div>
          {card.link.kind === "live" && <LiveLink link={card.link} />}
          <dl className="station-values">
            {serves && (
              <>
                <dt>Serving now</dt>
                <dd>
                  <SpacecraftName spacecraft={serves} />
                </dd>
              </>
            )}
            {card.link.kind === "totals" && (
              <>
                <dt>Last pass</dt>
                <dd className="mono">{card.link.text}</dd>
              </>
            )}
            <NextPassRows nextPass={card.nextPass} paused={card.predictionsPaused} />
          </dl>
        </div>
      </div>
      <div className="station-foot">
        <MaintenanceLine line={card.maintenance} />
        <a
          className="show-on-globe"
          href={SCREEN_PATHS["orbit-tracking"]}
          onClick={(event) => {
            if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
            event.preventDefault();
            onShowOnGlobe(card.stationId);
          }}
        >
          Show on globe<span className="visually-hidden">: {card.name}</span>
        </a>
      </div>
    </article>
  );
}

function SkeletonCard() {
  return (
    <div className="surface card station skeleton-card" aria-hidden="true">
      <div className="station-head">
        <span className="skeleton tile" />
        <div className="station-title">
          <span className="skeleton name" />
          <span className="skeleton line" />
        </div>
      </div>
      <div className="station-body">
        <span className="skeleton sky" />
        <div className="station-values">
          <span className="skeleton line" />
          <span className="skeleton short" />
          <span className="skeleton line" />
          <span className="skeleton short" />
        </div>
      </div>
    </div>
  );
}

/** Announce each change of Prime station seen between two `/contact` answers, once. */
function usePrimeChange(contact: Contact | null, onPrimeChange: (text: string) => void) {
  const previous = useRef<Contact | null>(null);
  useEffect(() => {
    if (contact === null) {
      // After an outage the next answer starts afresh, like the first Prime station of a Pass.
      previous.current = null;
      return;
    }
    if (contact === previous.current) return;
    const notice = primeChangeNotice(previous.current, contact);
    previous.current = contact;
    if (notice) onPrimeChange(notice);
  }, [contact, onPrimeChange]);
}

/**
 * The Ground Stations screen (S4): one card per station, in catalogue order, with its next pass
 * and, during contact, its live link from the Ground Station Emulator.
 */
export function GroundStations({
  passes,
  stationsLoad,
  contact,
  nowMs,
  focusStationId,
  onStationFocused,
  onShowOnGlobe,
  onPrimeChange,
  greying,
  conflicts,
  conflictWanted,
  onConflictShown,
  onConflictChosen,
  onPlanAll,
}: GroundStationsProps) {
  const fleet = useFleet();
  const { spacecraft } = useMissionAddresses();
  const contactLost = isLost(contact);
  usePrimeChange(contactLost ? null : contact.latest, onPrimeChange);
  const skyPaths = useSkyPaths(
    skyPlotPassIds(passes.latest, stationsLoad.stations, nowMs, greying),
  );
  const view = groundStationsView({
    stations: stationsLoad.stations,
    stationsStatus: stationsLoad.status,
    passes: passes.latest,
    passesLost: isLost(passes),
    contact: contact.latest,
    contactLost,
    servingOther: greying.servingOther,
    skyPaths,
    nowMs,
  });

  useEffect(() => {
    if (focusStationId !== null && view.kind === "cards" && showStationCard(focusStationId)) {
      onStationFocused();
    }
  }, [focusStationId, view.kind, onStationFocused]);

  const headline = view.kind === "cards" ? view.summary : "Loading the stations";

  return (
    <section className="screen ground-stations" aria-labelledby="ground-stations-title">
      <header className="screen-head">
        <div>
          <h1 id="ground-stations-title">Ground Stations</h1>
          <p className="screen-line">
            {headline}
            {flyingOf(fleet).length > 1 && ` · Links and passes are ${spacecraft.name}'s`}
          </p>
        </div>
        <div className="actions">
          <NotesButton screen="ground-stations" className="screen-notes-button" />
        </div>
      </header>
      {/* Each card says it too; this announces the loss once rather than six times. */}
      <p className="visually-hidden" role="status">
        {view.kind === "cards" && view.emulatorLost
          ? "The Ground Station Emulator isn't responding. Retrying."
          : ""}
      </p>
      {view.kind === "no-stations" && (
        <p className="empty-state">
          The station list isn&apos;t loaded: Flight Dynamics isn&apos;t responding. Retrying.
        </p>
      )}
      <ConflictsCard
        conflicts={conflicts}
        stations={stationsLoad.stations}
        nowMs={nowMs}
        wanted={conflictWanted}
        onShown={onConflictShown}
        onChosen={onConflictChosen}
        onPlanAll={onPlanAll}
      />
      <div className="station-grid" aria-busy={view.kind === "loading"}>
        {view.kind === "loading" &&
          Array.from({ length: SKELETON_CARDS }, (_, index) => <SkeletonCard key={index} />)}
        {view.kind === "cards" &&
          view.cards.map((card) => (
            <GroundStationCard
              key={card.stationId}
              card={card}
              emulatorLost={view.emulatorLost}
              serves={
                flyingOf(fleet).length < 2
                  ? null
                  : (fleet.spacecraft.find(
                      (each) =>
                        each.noradId ===
                        contact.latest?.stations.find(
                          (station) => station.station_id === card.stationId,
                        )?.serving,
                    ) ?? null)
              }
              onShowOnGlobe={onShowOnGlobe}
            />
          ))}
      </div>
    </section>
  );
}
