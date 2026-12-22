import { useEffect, useRef, useState } from "react";

import { ALL_LAYERS_ON } from "../orbit/layers";
import { drawGlobe } from "../orbit/globe/drawGlobe";
import { type GlobeView, projectAboveEarth } from "../orbit/globe/projection";
import { Skeleton } from "../payload/Skeleton";
import { isLost, usePoll } from "../polling/usePoll";
import { useWidth } from "../telemetry/useWidth";
import {
  askCelesTrakAgain,
  orbitUrl,
  parseCatSatOrbit,
  parseTimeline,
  REPLAY_URL,
  type Stretch,
} from "./replayApi";
import { replayGlobeScene } from "./replayView";

const ORBIT_POLL_MS = 1_000;
const TIMELINE_POLL_MS = 10_000;
const GLOBE_HEIGHT_PX = 260;
/** A station is drawn while this far round the visible side; nearer the limb it is hidden. */
const STATION_MIN_FACING = 0.05;

/** S16's globe: S1's own drawing, at card size, with no layers panel, zoom or turning. */
const LAYERS = {
  ...ALL_LAYERS_ON,
  footprint: false,
  groundStations: false,
  stationNames: false,
  countryNames: false,
  images: false,
  plannedCaptures: false,
};

type ReplayGlobeProps = {
  stretch: Stretch;
  atIso: string;
  /** Says the stretch now has an element set, so the list is read again. */
  onElementSetKept: () => void;
};

/** CatSat on the globe at the playhead, following it, with the SatNOGS stations hearing it. */
export function ReplayGlobe({ stretch, atIso, onElementSetKept }: ReplayGlobeProps) {
  const timeline = usePoll(
    `${REPLAY_URL}/stretches/${encodeURIComponent(stretch.id)}/timeline`,
    TIMELINE_POLL_MS,
    parseTimeline,
  );
  const heard = timeline.latest?.heard ?? [];
  const orbit = usePoll(orbitUrl(stretch.id, atIso), ORBIT_POLL_MS, parseCatSatOrbit, {
    refreshKey: String(stretch.element_set !== null),
  });
  const [areaRef, width] = useWidth<HTMLDivElement>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const scene =
    orbit.latest?.kind === "track" ? replayGlobeScene(orbit.latest, heard, stretch, atIso) : null;
  const view: GlobeView | null =
    scene === null || width === 0
      ? null
      : {
          centreX: width / 2,
          centreY: GLOBE_HEIGHT_PX / 2,
          radius: Math.min(width, GLOBE_HEIGHT_PX) * 0.42,
          centreLongitude: scene.spacecraft.longitudeDeg,
          centreLatitude: Math.max(-60, Math.min(60, scene.spacecraft.latitudeDeg)),
        };

  useEffect(() => {
    const element = canvas.current;
    if (element === null || scene === null || view === null) return;
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    element.width = Math.round(width * scale);
    element.height = Math.round(GLOBE_HEIGHT_PX * scale);
    const context = element.getContext("2d");
    if (context === null) return;
    context.setTransform(scale, 0, 0, scale, 0, 0);
    drawGlobe(context, { width, height: GLOBE_HEIGHT_PX }, view, {
      spacecraft: scene.spacecraft,
      others: [],
      track: scene.track,
      ring: scene.ring,
      stale: false,
      sun: scene.sun,
      stations: [],
      stationStatuses: new Map(),
      layers: LAYERS,
      contacts: [],
      selectedPass: null,
      footprints: [],
      plannedCaptures: [],
    });
  });

  const ask = async () => {
    setAsking(true);
    setProblem(null);
    try {
      await askCelesTrakAgain(stretch.id);
      onElementSetKept();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setAsking(false);
    }
  };

  const stations =
    scene === null || view === null
      ? []
      : scene.hearing.flatMap((station) => {
          const point = projectAboveEarth(station.longitudeDeg, station.latitudeDeg, 1, view);
          return point.facing < STATION_MIN_FACING ? [] : [{ ...station, x: point.x, y: point.y }];
        });

  return (
    <section
      className={`surface card replay-globe${isLost(orbit) ? " greyed" : ""}`}
      aria-labelledby="replay-globe-title"
    >
      <div className="card-head">
        <h3 id="replay-globe-title">CatSat</h3>
        {orbit.latest?.kind === "track" && (
          <span className="muted">
            Element set{" "}
            {new Date(orbit.latest.element_set_epoch).toLocaleDateString("en-GB", {
              day: "numeric",
              month: "short",
              timeZone: "UTC",
            })}{" "}
            {orbit.latest.element_set_epoch.slice(11, 16)} UTC
          </span>
        )}
      </div>
      <div
        className="replay-globe-area"
        ref={areaRef}
        style={{ height: orbit.latest?.kind === "track" ? GLOBE_HEIGHT_PX : undefined }}
      >
        {orbit.latest === null ? (
          isLost(orbit) ? (
            <p className="muted" role="status">
              The replay service isn&apos;t responding. Retrying.
            </p>
          ) : (
            <Skeleton rows={4} />
          )
        ) : orbit.latest.kind === "no_orbit" ? (
          <div className="replay-no-orbit">
            <p className="muted">
              No orbit for this stretch: CelesTrak gave no element set when it was fetched.
            </p>
            <button
              type="button"
              className="button small"
              disabled={asking}
              onClick={() => void ask()}
            >
              {asking ? "Asking CelesTrak" : "Ask CelesTrak again"}
            </button>
            {problem !== null && <p className="replay-reason">{problem}</p>}
          </div>
        ) : (
          <>
            <canvas
              ref={canvas}
              style={{ width, height: GLOBE_HEIGHT_PX }}
              role="img"
              aria-label={`CatSat over ${scene?.spacecraft.latitudeDeg.toFixed(1)}°, ${scene?.spacecraft.longitudeDeg.toFixed(1)}°${
                stations.length > 0
                  ? `, heard by ${stations.map((each) => each.observer).join(", ")}`
                  : ""
              }`}
            />
            {stations.map((station) => (
              <span
                key={station.observer}
                className="replay-globe-station"
                style={{ left: station.x, top: station.y }}
                title={station.observer}
              />
            ))}
          </>
        )}
      </div>
    </section>
  );
}
