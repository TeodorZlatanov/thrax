import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer, PassSummary } from "./passesApi";
import "./PassPanel.css";
import {
  formatDuration,
  formatPassTime,
  isInProgress,
  passProgress,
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
          <dd className="mono">{formatPassTime(pass.los, nowMs)}</dd>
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

function PassListBody({ answer, stale, nowMs, stations }: PassPanelProps) {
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
  const passes = passesStillToEnd(answer.passes, nowMs);
  if (passes.length === 0) {
    return <p className="pass-empty">No passes in the next 24 hours.</p>;
  }
  return (
    <ol className={`pass-list${stale ? " stale" : ""}`}>
      {passes.map((pass) => (
        <PassRow
          key={pass.id}
          pass={pass}
          name={stationName(stations, pass.station_id)}
          nowMs={nowMs}
        />
      ))}
    </ol>
  );
}

/** The pass panel on the right of Orbit Tracking: every pass in the next 24 hours, soonest first. */
export function PassPanel(props: PassPanelProps) {
  const { stale } = props;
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
      {stale && (
        <p className="pass-problem" role="status">
          Predictions paused: Flight Dynamics isn't responding. Retrying.
        </p>
      )}
      <PassListBody {...props} />
    </aside>
  );
}
