import { useId, useMemo, useState } from "react";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer, PassList, PassSummary } from "./passesApi";
import {
  ALL_STATIONS,
  filterShows,
  type PassFilter,
  readPassFilter,
  savePassFilter,
} from "./passFilter";
import "./PassPanel.css";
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

type PassPanelProps = {
  answer: PassesAnswer | null;
  stale: boolean;
  /** The Sim Clock now, in ms since the epoch; browser time while its feed is lost. */
  nowMs: number;
  stations: readonly GroundStation[];
};

function stationName(stations: readonly GroundStation[], id: string): string {
  return stations.find((station) => station.id === id)?.name ?? id;
}

function PassRow({ pass, name, nowMs }: { pass: PassSummary; name: string; nowMs: number }) {
  const inProgress = isInProgress(pass, nowMs);
  return (
    <li className={`pass-row${inProgress ? " in-progress" : ""}`}>
      <div className="pass-row-head">
        <span className="pass-station">{name}</span>
        {inProgress && <span className="chip nominal">IN PROGRESS</span>}
        <span className="pass-aos">
          <span className="visually-hidden">AOS </span>
          <time className="mono" dateTime={pass.aos}>
            {formatPassTime(pass.aos, nowMs)}
          </time>
        </span>
      </div>
      <dl className="pass-row-values">
        <div>
          <dt>LOS</dt>
          <dd className="mono">{formatPassTime(pass.los, Date.parse(pass.aos))}</dd>
        </div>
        <div>
          <dt>Duration</dt>
          <dd className="mono">{formatDuration(pass.duration_s)}</dd>
        </div>
        <div>
          <dt>Max El</dt>
          <dd className="mono">{pass.max_elevation_deg.toFixed(1)}°</dd>
        </div>
      </dl>
      {inProgress && (
        <div className="pass-progress" aria-hidden="true">
          <i style={{ width: `${passProgress(pass, nowMs) * 100}%` }} />
        </div>
      )}
      <p className="pass-directions">
        <span aria-hidden="true">
          {pass.aos_compass} → {pass.los_compass}
        </span>
        <span className="visually-hidden">
          Rises in the {pass.aos_compass}, sets in the {pass.los_compass}
        </span>
      </p>
    </li>
  );
}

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
    <section className="pass-card idle" aria-label="Next pass">
      <div className="pass-card-head">
        <span className="pass-card-state">
          <span aria-hidden="true">○ </span>No contact
        </span>
        <span>{name}</span>
      </div>
      <p className="pass-card-title">
        Next AOS <span className="mono">{formatPassTime(pass.aos, nowMs)}</span> UTC
      </p>
      <dl className="pass-card-stats">
        <div>
          <dt>Countdown</dt>
          <dd className="mono">{formatCountdown(Date.parse(pass.aos) - nowMs)}</dd>
        </div>
        <div>
          <dt>Max El</dt>
          <dd className="mono">{pass.max_elevation_deg.toFixed(1)}°</dd>
        </div>
        <div>
          <dt>Duration</dt>
          <dd className="mono">{formatDuration(pass.duration_s)}</dd>
        </div>
      </dl>
    </section>
  );
}

function emptyMessage(answer: PassList, filter: PassFilter, stations: readonly GroundStation[]) {
  if (filter.kind === "all") return "No passes in the next 24 hours.";
  const name = stationName(stations, filter.stationId);
  const later = answer.after_24_hours.find(
    (entry) => entry.station_id === filter.stationId,
  )?.next_pass;
  return later
    ? `No passes over ${name} in the next 24 hours. Next one: ${formatLaterAos(later)}.`
    : `No passes over ${name} in the next 7 days.`;
}

type PassListBodyProps = PassPanelProps & { filter: PassFilter };

function PassListBody({ answer, stale, nowMs, stations, filter }: PassListBodyProps) {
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
  if (passes.length === 0) {
    return <p className="pass-empty">{emptyMessage(answer, filter, stations)}</p>;
  }
  const next = nextPass(passes, nowMs);
  const showNext = next !== null && passesInProgress(passes, nowMs).length === 0;
  return (
    <div className={`pass-panel-body${stale ? " stale" : ""}`}>
      {showNext && (
        <NextAosCard pass={next} name={stationName(stations, next.station_id)} nowMs={nowMs} />
      )}
      <ol className="pass-list">
        {passes.map((pass) => (
          <PassRow
            key={pass.id}
            pass={pass}
            name={stationName(stations, pass.station_id)}
            nowMs={nowMs}
          />
        ))}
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
  const id = useId();
  return (
    <div className="pass-filter">
      <label htmlFor={id}>Station</label>
      <select
        id={id}
        className="select"
        value={filter.kind === "all" ? "" : filter.stationId}
        onChange={(event) =>
          onChange(
            event.target.value === ""
              ? ALL_STATIONS
              : { kind: "station", stationId: event.target.value },
          )
        }
      >
        <option value="">All stations</option>
        {stations.map((station) => (
          <option key={station.id} value={station.id}>
            {station.name}
          </option>
        ))}
      </select>
    </div>
  );
}

/** The pass panel on the right of Orbit Tracking: every pass in the next 24 hours, soonest first. */
export function PassPanel(props: PassPanelProps) {
  const { stale, stations } = props;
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
    <aside className="pass-panel" aria-labelledby="pass-panel-title">
      <div className="pass-panel-head">
        <span className="muted">Pass Monitor</span>
        {stale ? (
          <span className="chip warning">PAUSED</span>
        ) : (
          <span className="chip nominal">LIVE</span>
        )}
      </div>
      <h2 id="pass-panel-title">Next 24 hours</h2>
      <StationFilter filter={filter} stations={stations} onChange={changeFilter} />
      {stale && (
        <p className="pass-problem" role="status">
          Predictions paused: Flight Dynamics isn't responding. Retrying.
        </p>
      )}
      <PassListBody {...props} filter={filter} />
    </aside>
  );
}
