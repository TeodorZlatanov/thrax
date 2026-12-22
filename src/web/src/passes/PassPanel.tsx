import { memo, useMemo, useState } from "react";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import { lookAheadTo } from "../orbit/lookAhead";
import type { LookAnglesNow, PassesAnswer, PassList, PassSummary } from "./passesApi";
import {
  ALL_STATIONS,
  filterShows,
  type PassFilter,
  readPassFilter,
  savePassFilter,
} from "./passFilter";
import { Select } from "../controls/Select";
import { LightIcon } from "../eclipses/LightIcon";
import type { SpacecraftIdentity } from "../mission/fleetApi";
import { SpacecraftName } from "../mission/SpacecraftName";
import type { OtherPasses } from "../orbit/useOtherPasses";
import type { StationConflict } from "../stations/conflictsApi";
import { conflictOf } from "../stations/conflictsView";
import "./PassPanel.css";
import { formatGreyedReason, greyedReason, type GreyingContext, usablePasses } from "./passGreying";
import { passIllumination, passIlluminationChanges } from "./passIllumination";
import { PASS_CARD_ID, PASS_PANEL_ID } from "./passCard";
import {
  formatCountdown,
  formatDuration,
  formatLaterAos,
  formatPassTime,
  isInProgress,
  nextPass,
  passProgress,
  passesInProgress,
  passesStillToEnd,
} from "./passTimes";

/** A pass, by the spacecraft that flies it and its id: two spacecraft can share an id. */
export type ChosenPass = { noradId: number; id: string };

type PassPanelProps = {
  answer: PassesAnswer | null;
  stale: boolean;
  /** The Sim Clock now, in ms since the epoch; browser time while its feed is lost. */
  nowMs: number;
  stations: readonly GroundStation[];
  /** Whether the stations are Offline, which greys every pass. */
  greying: GreyingContext;
  /** The latest look angles, polled once a second while a pass is in progress. */
  lookAngles: LookAnglesNow | null;
  /** Whether the look angles have stopped arriving. */
  lookAnglesStale: boolean;
  /** The expanded row's pass, highlighted on the globe; null when none is. */
  selectedPass: ChosenPass | null;
  onSelectPass: (pass: ChosenPass | null) => void;
  /** Whether the globe shows the expanded row's pass at its highest point, not now. */
  previewing: boolean;
  /** Show the globe as it will be at a UTC time. */
  onPreview: (utc: string) => void;
  onBackToLive: () => void;
  /** The Active spacecraft, whose passes `answer` holds. */
  spacecraft: SpacecraftIdentity;
  /** The rest of the fleet's passes, listed beside them. */
  others: readonly OtherPasses[];
  conflicts: readonly StationConflict[];
  onOpenConflict: (conflictId: string) => void;
};

function stationName(stations: readonly GroundStation[], id: string): string {
  return stations.find((station) => station.id === id)?.name ?? id;
}

type PassRowProps = {
  pass: PassSummary;
  name: string;
  /** Its AOS as the list shows it. */
  aos: string;
  /** How far through it is, from 0 to 1; null when it isn't a contact in progress. */
  progress: number | null;
  /** Why it brings nothing down; null when it does. */
  greyed: string | null;
  expanded: boolean;
  noradId: number;
  onSelect: (pass: ChosenPass | null) => void;
  /** Whose pass it is; null while one spacecraft flies, and nothing needs telling apart. */
  spacecraft: SpacecraftIdentity | null;
  conflictId: string | null;
  /** When the conflict begins and who gets the station. */
  conflictLine: string | null;
  onOpenConflict: (conflictId: string) => void;
  /** The expanded row's button for the globe; null when its highest point can't be shown. */
  globeButton: { label: string; onClick: () => void } | null;
};

/** Whether a row would look the same: a new poll's answer holds equal Passes in new objects. */
function sameRow(before: PassRowProps, after: PassRowProps): boolean {
  const { pass, ...others } = before;
  const keys = Object.keys(others) as (keyof typeof others)[];
  return (
    keys.every((key) => Object.is(before[key], after[key])) &&
    (pass === after.pass || JSON.stringify(pass) === JSON.stringify(after.pass))
  );
}

/** The light during a pass: "Sunlit", "Eclipse", or its changes ("Sunlit → eclipse"). */
function PassLight({ pass, wordShown = true }: { pass: PassSummary; wordShown?: boolean }) {
  const { icon, label } = passIllumination(pass);
  return (
    <span className="pass-light" title={wordShown ? undefined : label}>
      <LightIcon name={icon} size={14} />
      <span className={wordShown ? undefined : "visually-hidden"}>{label}</span>
    </span>
  );
}

/**
 * One Pass of the list. A full fleet has over a hundred and the Sim Clock ticks every second, so
 * a row takes what it shows, not the time, and is drawn again only when that changes.
 */
const PassRow = memo(function PassRow({
  pass,
  name,
  aos,
  progress,
  greyed,
  expanded,
  noradId,
  onSelect,
  spacecraft,
  conflictId,
  conflictLine,
  onOpenConflict,
  globeButton,
}: PassRowProps) {
  const inProgress = progress !== null;
  const detailId = `pass-detail-${spacecraft?.noradId ?? "only"}-${pass.id}`;
  const rowState = greyed ? " greyed" : inProgress ? " in-progress" : "";
  return (
    <li className={`pass-row${rowState}${expanded ? " expanded" : ""}`}>
      <button
        type="button"
        className="pass-row-head"
        aria-expanded={expanded}
        aria-controls={detailId}
        onClick={() => onSelect(expanded ? null : { noradId, id: pass.id })}
      >
        <span className="pass-station">{name}</span>
        <span className="pass-times mono">
          {inProgress ? (
            <span className="pass-now">
              <span className="visually-hidden">In progress </span>now
            </span>
          ) : (
            <>
              <span className="visually-hidden">AOS </span>
              <time dateTime={pass.aos}>{aos}</time>
            </>
          )}
          <span aria-hidden="true"> → </span>
          <span className="visually-hidden">LOS </span>
          <time dateTime={pass.los}>{formatPassTime(pass.los, Date.parse(pass.aos))}</time>
        </span>
      </button>
      <div className="pass-row-facts">
        {spacecraft && <SpacecraftName spacecraft={spacecraft} />}
        <span className="pass-figures">
          <span className="mono">
            <span className="visually-hidden">Max elevation </span>
            {pass.max_elevation_deg.toFixed(1)}°
          </span>
          <span className="mono">{formatDuration(pass.duration_s)}</span>
          {greyed === null && <PassLight pass={pass} wordShown={false} />}
        </span>
      </div>
      {greyed && <p className="pass-greyed-reason">{greyed}</p>}
      {inProgress && (
        <div className="pass-progress" aria-hidden="true">
          <i style={{ width: `${progress * 100}%` }} />
        </div>
      )}
      {conflictId && (
        <button type="button" className="pass-conflict" onClick={() => onOpenConflict(conflictId)}>
          <span className="chip warning">CONFLICT</span>
          {conflictLine}
        </button>
      )}
      {expanded && (
        <dl id={detailId} className="pass-row-detail">
          <div>
            <dt>AOS azimuth</dt>
            <dd className="mono">
              {pass.aos_azimuth_deg.toFixed(1)}° {pass.aos_compass}
            </dd>
          </div>
          <div>
            <dt>LOS azimuth</dt>
            <dd className="mono">
              {pass.los_azimuth_deg.toFixed(1)}° {pass.los_compass}
            </dd>
          </div>
          <div>
            <dt>Max El at</dt>
            <dd className="mono">{formatPassTime(pass.max_elevation_utc, Date.parse(pass.aos))}</dd>
          </div>
          <div className="pass-row-light">
            <PassLight pass={pass} />
            {globeButton && (
              <button type="button" className="button small" onClick={globeButton.onClick}>
                {globeButton.label}
              </button>
            )}
          </div>
          {passIlluminationChanges(pass).map((line) => (
            <p key={line} className="pass-row-change mono">
              {line}
            </p>
          ))}
        </dl>
      )}
    </li>
  );
}, sameRow);

function SkeletonRows() {
  return (
    <ol className="pass-list" aria-hidden="true">
      {[0, 1, 2].map((row) => (
        <li key={row} className="pass-row skeleton">
          <span />
          <span />
          <span />
        </li>
      ))}
    </ol>
  );
}

function NextAosCard({ pass, name, nowMs }: { pass: PassSummary; name: string; nowMs: number }) {
  return (
    <section id={PASS_CARD_ID} tabIndex={-1} className="pass-card idle" aria-label="Next pass">
      <div className="pass-card-head">
        <span className="pass-card-state">
          <span aria-hidden="true">○ </span>No contact
        </span>
        <span>{name}</span>
      </div>
      <p className="pass-card-title">
        <span>
          AOS <span className="mono">{formatPassTime(pass.aos, nowMs)}</span> UTC
        </span>
        <span>
          in <span className="mono">{formatCountdown(Date.parse(pass.aos) - nowMs)}</span>
        </span>
      </p>
      <dl className="pass-card-stats">
        <div>
          <dt>Max El</dt>
          <dd className="mono">{pass.max_elevation_deg.toFixed(1)}°</dd>
        </div>
        <div>
          <dt className="visually-hidden">Duration</dt>
          <dd className="mono">{formatDuration(pass.duration_s)}</dd>
        </div>
        <PassLight pass={pass} />
      </dl>
    </section>
  );
}

type CurrentPassCardProps = {
  passes: readonly PassSummary[];
  stations: readonly GroundStation[];
  nowMs: number;
  lookAngles: LookAnglesNow | null;
  lookAnglesStale: boolean;
};

function CurrentPassCard({
  passes,
  stations,
  nowMs,
  lookAngles,
  lookAnglesStale,
}: CurrentPassCardProps) {
  return (
    <section
      id={PASS_CARD_ID}
      tabIndex={-1}
      className="pass-card current"
      aria-label="Pass in progress"
    >
      {passes.map((pass) => {
        // Only angles from during this pass count; older ones belong to another time.
        const fromThisPass =
          lookAngles !== null && Date.parse(lookAngles.sim_clock_utc) >= Date.parse(pass.aos);
        const seen = fromThisPass
          ? lookAngles.stations.find((station) => station.station_id === pass.station_id)
          : undefined;
        return (
          <div key={pass.id} className="pass-card-block">
            <div className="pass-card-head">
              <span className="pass-card-state nominal">
                <span className="status-dot nominal" aria-hidden="true" />
                Pass in progress
              </span>
              <span>{stationName(stations, pass.station_id)}</span>
            </div>
            <p className="pass-card-title">
              <span>
                LOS in <span className="mono">{formatCountdown(Date.parse(pass.los) - nowMs)}</span>
              </span>
              <PassLight pass={pass} />
            </p>
            <dl className={`pass-card-stats${lookAnglesStale ? " stale" : ""}`}>
              <div>
                <dt>El</dt>
                <dd className="mono">{seen ? `${seen.elevation_deg.toFixed(1)}°` : "—"}</dd>
              </div>
              <div>
                <dt>Az</dt>
                <dd className="mono">
                  {seen ? `${Math.round(seen.azimuth_deg)}° ${seen.azimuth_compass}` : "—"}
                </dd>
              </div>
              <div>
                <dt>Range</dt>
                <dd className="mono">{seen ? `${Math.round(seen.range_km)} km` : "—"}</dd>
              </div>
            </dl>
            <div className="pass-progress" aria-hidden="true">
              <i style={{ width: `${passProgress(pass, nowMs) * 100}%` }} />
            </div>
          </div>
        );
      })}
      {lookAnglesStale && (
        <p className="pass-card-problem">Look angles stale: Flight Dynamics isn't responding.</p>
      )}
    </section>
  );
}

/** The empty list's message; the first pass after the 24 hours is named only when it is usable. */
function emptyMessage(
  answer: PassList,
  filter: PassFilter,
  stations: readonly GroundStation[],
  greying: GreyingContext,
) {
  if (filter.kind === "all") return "No passes in the next 24 hours.";
  const name = stationName(stations, filter.stationId);
  const later = answer.after_24_hours.find(
    (entry) => entry.station_id === filter.stationId,
  )?.next_pass;
  if (!later) return `No passes over ${name} in the next 7 days.`;
  return greyedReason(later, greying) === null
    ? `No passes over ${name} in the next 24 hours. Next one: ${formatLaterAos(later)}.`
    : `No passes over ${name} in the next 24 hours.`;
}

type PassListBodyProps = PassPanelProps & {
  filter: PassFilter;
  /** Whose passes to list, by catalogue number; null lists every spacecraft's. */
  onlySpacecraft: number | null;
};

function PassListBody({
  answer,
  stale,
  nowMs,
  stations,
  greying,
  filter,
  lookAngles,
  lookAnglesStale,
  selectedPass,
  onSelectPass,
  previewing,
  onPreview,
  onBackToLive,
  spacecraft,
  others,
  onlySpacecraft,
  conflicts,
  onOpenConflict,
}: PassListBodyProps) {
  if (answer === null || answer.kind === "computing") {
    return (
      <>
        <p className="visually-hidden" role="status">
          Predicting passes
        </p>
        <SkeletonRows />
      </>
    );
  }
  if (answer.kind === "no_orbit_data") {
    const retryAt = answer.next_fetch_at.slice(11, 16);
    return (
      <p className="pass-empty">No orbit data yet. Thrax will retry CelesTrak at {retryAt} UTC.</p>
    );
  }
  const shows = (stationId: string) => filterShows(filter, stationId);
  const passes = passesStillToEnd(answer.passes, nowMs).filter((pass) => shows(pass.station_id));
  const rows = [
    { spacecraft, passes },
    ...others.map((each) => ({
      spacecraft: each.spacecraft,
      passes: passesStillToEnd(each.passes, nowMs).filter((pass) => shows(pass.station_id)),
    })),
  ]
    .filter((each) => onlySpacecraft === null || each.spacecraft.noradId === onlySpacecraft)
    .flatMap((each) => each.passes.map((pass) => ({ pass, spacecraft: each.spacecraft })))
    .toSorted((a, b) => Date.parse(a.pass.aos) - Date.parse(b.pass.aos));
  const nameOf = (noradId: number) =>
    [spacecraft, ...others.map((each) => each.spacecraft)].find((each) => each.noradId === noradId)
      ?.name ?? null;
  if (rows.length === 0) {
    const other = others.find((each) => each.spacecraft.noradId === onlySpacecraft);
    const whose = other ? other.answer : answer;
    return (
      <p className="pass-empty">
        {whose?.kind === "passes"
          ? emptyMessage(whose, filter, stations, greying)
          : whose?.kind === "no_orbit_data"
            ? `No orbit data for ${other?.spacecraft.name} yet.`
            : `Predicting ${other?.spacecraft.name}'s passes.`}
      </p>
    );
  }
  const usable = usablePasses(passes, greying);
  const current = passesInProgress(usable, nowMs);
  const next = nextPass(usable, nowMs);
  return (
    <div className={`pass-panel-body${stale ? " stale" : ""}`}>
      {current.length > 0 ? (
        <CurrentPassCard
          passes={current}
          stations={stations}
          nowMs={nowMs}
          lookAngles={lookAngles}
          lookAnglesStale={lookAnglesStale}
        />
      ) : (
        next && (
          <NextAosCard pass={next} name={stationName(stations, next.station_id)} nowMs={nowMs} />
        )
      )}
      <ol className="pass-list">
        {rows.map(({ pass, spacecraft: flies }) => {
          const { noradId } = flies;
          const expanded = selectedPass?.id === pass.id && selectedPass.noradId === noradId;
          const conflict = conflictOf(conflicts, noradId, pass.id);
          const reason = greyedReason(
            pass,
            noradId === spacecraft.noradId ? greying : { emulatorLost: greying.emulatorLost },
          );
          // A greyed pass brings nothing down, so it isn't shown as a contact in progress.
          const inProgress = reason === null && isInProgress(pass, nowMs);
          const globeButton = !expanded
            ? null
            : previewing
              ? { label: "Back to live", onClick: onBackToLive }
              : lookAheadTo(pass.max_elevation_utc, nowMs) !== null
                ? { label: "Show on globe", onClick: () => onPreview(pass.max_elevation_utc) }
                : null;
          return (
            <PassRow
              key={`${noradId}-${pass.id}`}
              pass={pass}
              name={stationName(stations, pass.station_id)}
              aos={formatPassTime(pass.aos, nowMs)}
              progress={inProgress ? passProgress(pass, nowMs) : null}
              greyed={reason && formatGreyedReason(reason, nowMs)}
              expanded={expanded}
              noradId={noradId}
              onSelect={onSelectPass}
              spacecraft={others.length > 0 ? flies : null}
              conflictId={conflict?.id ?? null}
              conflictLine={
                conflict &&
                `${formatPassTime(conflict.overlapStart, nowMs)} · ${nameOf(conflict.getsTheStation)} gets it`
              }
              onOpenConflict={onOpenConflict}
              globeButton={globeButton}
            />
          );
        })}
      </ol>
    </div>
  );
}

function StationFilter({
  filter,
  stations,
  onChange,
}: {
  filter: PassFilter;
  stations: readonly GroundStation[];
  onChange: (filter: PassFilter) => void;
}) {
  const options = [
    { value: "", label: "All stations" },
    ...stations.map((station) => ({ value: station.id, label: station.name })),
  ];
  return (
    <Select
      label="Station"
      labelDisplay="hidden"
      value={filter.kind === "all" ? "" : filter.stationId}
      options={options}
      onChange={(stationId) =>
        onChange(stationId === "" ? ALL_STATIONS : { kind: "station", stationId })
      }
    />
  );
}

/** The pass panel on the right of Orbit Tracking: every pass in the next 24 hours, soonest first. */
export function PassPanel(props: PassPanelProps) {
  const { stale, stations, spacecraft, others } = props;
  const [onlySpacecraft, setOnlySpacecraft] = useState<number | null>(null);
  const stationIds = stations.map((station) => station.id).join(" ");
  // The saved filter can only be checked against the catalogue once the stations have loaded.
  const savedFilter = useMemo(
    () => readPassFilter(stationIds === "" ? [] : stationIds.split(" ")),
    [stationIds],
  );
  const [chosenFilter, setChosenFilter] = useState<PassFilter | null>(null);
  const filter = chosenFilter ?? savedFilter;

  const changeFilter = (next: PassFilter) => {
    setChosenFilter(next);
    savePassFilter(next);
  };

  return (
    <aside
      id={PASS_PANEL_ID}
      tabIndex={-1}
      className="pass-panel"
      aria-labelledby="pass-panel-title"
    >
      <div className="pass-panel-head">
        <h2 id="pass-panel-title">Passes, next 24 hours</h2>
        {stale ? (
          <span className="chip warning">PAUSED</span>
        ) : (
          <span className="chip nominal">LIVE</span>
        )}
      </div>
      <div className="pass-filters">
        <StationFilter filter={filter} stations={stations} onChange={changeFilter} />
        {others.length > 0 && (
          <Select
            label="Spacecraft"
            labelDisplay="hidden"
            value={String(onlySpacecraft ?? "")}
            options={[
              { value: "", label: "Every spacecraft" },
              ...[spacecraft, ...others.map((each) => each.spacecraft)].map((each) => ({
                value: String(each.noradId),
                label: each.name,
              })),
            ]}
            onChange={(noradId) => setOnlySpacecraft(noradId === "" ? null : Number(noradId))}
          />
        )}
      </div>
      {stale && (
        <p className="pass-problem" role="status">
          Predictions paused: Flight Dynamics isn't responding. Retrying.
        </p>
      )}
      <PassListBody {...props} filter={filter} onlySpacecraft={onlySpacecraft} />
    </aside>
  );
}
