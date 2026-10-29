import { geoCircle, geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import landTopology from "world-atlas/land-110m.json";

import type { GroundStation } from "../flightDynamicsApi";
import type { LayerSettings } from "../layers";
import type { StationStatusKind } from "../../stations/stationStatus";
import { type GlobeView, projectAboveEarth } from "./projection";
import type { Ring, SplitTrack, TrackRun } from "./track";

/** The land outline, bundled with the app so the globe needs no network. */
const LAND = feature(
  landTopology as unknown as Topology<{ land: GeometryCollection }>,
  (landTopology as unknown as Topology<{ land: GeometryCollection }>).objects.land,
) as unknown as FeatureCollection<Polygon | MultiPolygon>;
const GRATICULE = geoGraticule10();

const EARTH_RADIUS_KM = 6378.137;
const LABEL_FONT = "600 11px Inter, system-ui, sans-serif";
const STATION_LABEL_FONT = "600 10px Inter, system-ui, sans-serif";
// The mock hides a station just before the limb, and its name a little earlier.
const STATION_MIN_FACING = 0.05;
const STATION_NAME_MIN_FACING = 0.25;

/** The spacecraft as the globe draws it. */
export type GlobeSpacecraft = {
  longitudeDeg: number;
  latitudeDeg: number;
  altitudeKm: number;
  footprintRadiusDeg: number;
  stale: boolean;
};

/** Where the Sun is overhead, in degrees. */
export type GlobeSun = { latitudeDeg: number; longitudeDeg: number };

/** Everything the globe draws besides the Earth itself. */
export type GlobeScene = {
  spacecraft: GlobeSpacecraft | null;
  track: SplitTrack | null;
  ring: Ring | null;
  /** Whether the track and ring are from a Flight Dynamics that has stopped answering. */
  stale: boolean;
  sun: GlobeSun | null;
  stations: readonly GroundStation[];
  /** Each station's Station status by id; a station missing from it is drawn as unknown. */
  stationStatuses: ReadonlyMap<string, StationStatusKind>;
  layers: LayerSettings;
  /** The ids of the stations in a pass right now. */
  contacts: readonly string[];
  /** The pass expanded in the pass panel: its station and its ground track from AOS to LOS. */
  selectedPass: GlobeSelectedPass | null;
};

/** A pass to highlight: its id, its station, and the points under the spacecraft as [lon, lat]. */
export type GlobeSelectedPass = { id: string; stationId: string; track: [number, number][] };

/** Scatter fixed stars over the background canvas; drawn once per size. */
export function drawStars(context: CanvasRenderingContext2D, width: number, height: number) {
  context.clearRect(0, 0, width, height);
  // A fixed seed keeps the same sky on every resize, as in the mock.
  let seed = 42;
  const random = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const count = Math.round((width * height) / 4200);
  for (let index = 0; index < count; index++) {
    const x = random() * width;
    const y = random() * height;
    const size = random() * 1.5 + 0.3;
    const alpha = (random() * 0.7 + 0.15) * 0.8;
    context.fillStyle = `rgba(225, 242, 255, ${alpha})`;
    context.fillRect(x, y, size, size);
  }
}

function drawSphere(context: CanvasRenderingContext2D, view: GlobeView) {
  const { centreX: x, centreY: y, radius } = view;
  const atmosphere = context.createRadialGradient(x, y, radius * 0.92, x, y, radius * 1.28);
  atmosphere.addColorStop(0, "rgba(160, 220, 255, 0.6)");
  atmosphere.addColorStop(0.3, "rgba(110, 190, 255, 0.2)");
  atmosphere.addColorStop(1, "rgba(80, 160, 255, 0)");
  context.fillStyle = atmosphere;
  context.beginPath();
  context.arc(x, y, radius * 1.28, 0, 2 * Math.PI);
  context.fill();

  const ocean = context.createRadialGradient(
    x - radius * 0.35,
    y - radius * 0.6,
    radius * 0.05,
    x,
    y,
    radius * 1.05,
  );
  ocean.addColorStop(0, "#8fd2ff");
  ocean.addColorStop(0.28, "#3a92e8");
  ocean.addColorStop(0.65, "#1555b4");
  ocean.addColorStop(1, "#082c72");
  context.fillStyle = ocean;
  context.beginPath();
  context.arc(x, y, radius, 0, 2 * Math.PI);
  context.fill();
}

function drawSurface(context: CanvasRenderingContext2D, view: GlobeView, scene: GlobeScene) {
  const { layers, sun } = scene;
  const { centreX: x, centreY: y, radius } = view;
  context.save();
  context.beginPath();
  context.arc(x, y, radius, 0, 2 * Math.PI);
  context.clip();

  const projection = geoOrthographic()
    .rotate([-view.centreLongitude, -view.centreLatitude])
    .scale(radius)
    .translate([x, y])
    .clipAngle(90);
  const path = geoPath(projection, context);

  if (layers.graticule) {
    context.beginPath();
    path(GRATICULE);
    context.strokeStyle = "rgba(180, 225, 255, 0.13)";
    context.lineWidth = 0.8;
    context.stroke();
  }

  context.beginPath();
  path(LAND);
  context.fillStyle = "rgba(7, 38, 104, 0.62)";
  context.fill();
  context.strokeStyle = "rgba(170, 220, 255, 0.38)";
  context.lineWidth = 0.9;
  context.stroke();

  if (layers.dayNight && sun) {
    // Night is the hemisphere centred on the point opposite the Sun.
    const night = geoCircle()
      .center([sun.longitudeDeg + 180, -sun.latitudeDeg])
      .radius(90)();
    context.beginPath();
    path(night);
    context.fillStyle = "rgba(2, 12, 42, 0.36)";
    context.fill();
  }

  if (layers.groundTrack && scene.track) {
    const colour = scene.stale ? "255, 193, 85" : "200, 240, 255";
    context.lineWidth = 1.2;
    const drawRuns = (runs: readonly TrackRun[], opacity: number) => {
      context.strokeStyle = `rgba(${colour}, ${opacity})`;
      for (const run of runs) {
        context.setLineDash(run.inEclipse ? [4, 4] : []);
        context.beginPath();
        path({ type: "LineString", coordinates: run.points });
        context.stroke();
      }
      context.setLineDash([]);
    };
    drawRuns(scene.track.past, 0.18);
    drawRuns(scene.track.future, 0.4);
  }

  if (layers.groundTrack && scene.selectedPass) {
    context.lineWidth = 2;
    context.beginPath();
    path({ type: "LineString", coordinates: scene.selectedPass.track });
    context.strokeStyle = "#6cc4ff";
    context.stroke();
  }

  const { spacecraft } = scene;
  if (layers.footprint && spacecraft) {
    const footprint = geoCircle()
      .center([spacecraft.longitudeDeg, spacecraft.latitudeDeg])
      .radius(spacecraft.footprintRadiusDeg)();
    context.beginPath();
    path(footprint);
    context.fillStyle = spacecraft.stale ? "rgba(255, 193, 85, 0.1)" : "rgba(130, 215, 255, 0.12)";
    context.fill();
    context.setLineDash([3, 4]);
    context.strokeStyle = spacecraft.stale ? "rgba(255, 193, 85, 0.6)" : "rgba(170, 230, 255, 0.6)";
    context.lineWidth = 1;
    context.stroke();
    context.setLineDash([]);
  }

  // The mock's display texture: faint scan lines across the disc.
  context.fillStyle = "rgba(0, 20, 64, 0.2)";
  for (let line = y - radius; line < y + radius; line += 3) {
    context.fillRect(x - radius, line, 2 * radius, 1.2);
  }
  const shade = context.createRadialGradient(
    x - radius * 0.2,
    y - radius * 0.3,
    radius * 0.5,
    x,
    y,
    radius,
  );
  shade.addColorStop(0, "rgba(0, 10, 40, 0)");
  shade.addColorStop(1, "rgba(0, 10, 40, 0.5)");
  context.fillStyle = shade;
  context.fillRect(x - radius, y - radius, 2 * radius, 2 * radius);
  context.restore();

  const rim = context.createLinearGradient(
    x - radius,
    y - radius,
    x + radius * 0.6,
    y + radius * 0.6,
  );
  rim.addColorStop(0, "rgba(235, 248, 255, 0.95)");
  rim.addColorStop(0.5, "rgba(160, 220, 255, 0.35)");
  rim.addColorStop(1, "rgba(120, 190, 255, 0)");
  context.beginPath();
  context.arc(x, y, radius, 0, 2 * Math.PI);
  context.strokeStyle = rim;
  context.lineWidth = 2;
  context.stroke();
}

function drawTag(
  context: CanvasRenderingContext2D,
  x: number,
  y: number,
  text: string,
  stale: boolean,
) {
  context.font = LABEL_FONT;
  const width = context.measureText(text).width + 14;
  context.fillStyle = "rgba(8, 30, 70, 0.8)";
  context.strokeStyle = stale ? "rgba(255, 193, 85, 0.7)" : "rgba(160, 215, 255, 0.6)";
  context.lineWidth = 1;
  context.beginPath();
  context.roundRect(x, y, width, 20, 5);
  context.fill();
  context.stroke();
  context.fillStyle = stale ? "#ffc155" : "#eaf5ff";
  context.fillText(text, x + 7, y + 14);
}

function drawSpacecraft(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  spacecraft: GlobeSpacecraft,
) {
  const radiusRatio = (EARTH_RADIUS_KM + spacecraft.altitudeKm) / EARTH_RADIUS_KM;
  const point = projectAboveEarth(
    spacecraft.longitudeDeg,
    spacecraft.latitudeDeg,
    radiusRatio,
    view,
  );
  if (!point.visible) return;
  // Stale data is amber in the design brief.
  const glowColour = spacecraft.stale ? "255, 193, 85" : "170, 225, 255";
  const glow = context.createRadialGradient(point.x, point.y, 0, point.x, point.y, 22);
  glow.addColorStop(0, spacecraft.stale ? "rgba(255, 220, 160, 0.9)" : "rgba(255, 255, 255, 0.9)");
  glow.addColorStop(0.25, `rgba(${glowColour}, 0.5)`);
  glow.addColorStop(1, `rgba(${glowColour}, 0)`);
  context.fillStyle = glow;
  context.beginPath();
  context.arc(point.x, point.y, 22, 0, 2 * Math.PI);
  context.fill();
  context.fillStyle = spacecraft.stale ? "#ffc155" : "#ffffff";
  context.beginPath();
  context.arc(point.x, point.y, 4, 0, 2 * Math.PI);
  context.fill();
  const label = spacecraft.stale ? "BALKAN-2-SIM · stale" : "BALKAN-2-SIM";
  drawTag(context, point.x + 14, point.y - 30, label, spacecraft.stale);
}

function drawRing(context: CanvasRenderingContext2D, view: GlobeView, ring: Ring, stale: boolean) {
  const at = (index: number) => {
    const point = ring.points[index];
    const radiusRatio = (EARTH_RADIUS_KM + point.altitudeKm) / EARTH_RADIUS_KM;
    return projectAboveEarth(point.longitudeDeg, point.latitudeDeg, radiusRatio, view);
  };
  const glow = stale ? "255, 193, 85" : "150, 215, 255";
  const line = stale ? "255, 210, 140" : "235, 248, 255";
  // The last point is one period on, back where the ring started, so it closes the loop.
  const steps = ring.points.length - 1;
  // The mock's trail: brightest just behind the spacecraft, fading back round the orbit.
  let previous = at(ring.trailStart);
  for (let back = 1; back <= steps; back++) {
    const index = (((ring.trailStart - back) % steps) + steps) % steps;
    const current = at(back === steps ? ring.trailStart : index);
    if (previous.visible && current.visible) {
      const alpha = 0.12 + 0.88 * Math.pow(1 - back / steps, 2.4);
      context.beginPath();
      context.moveTo(previous.x, previous.y);
      context.lineTo(current.x, current.y);
      context.strokeStyle = `rgba(${glow}, ${alpha * 0.25})`;
      context.lineWidth = 7;
      context.stroke();
      context.strokeStyle = `rgba(${line}, ${alpha})`;
      context.lineWidth = 2;
      context.stroke();
    }
    previous = current;
  }
}

/** Each Station status's marker colour, as the dot and its faint ring; accent until known. */
const STATION_MARKER_COLOURS: Record<StationStatusKind, { dot: string; ring: string }> = {
  unknown: { dot: "#6cc4ff", ring: "rgba(108, 196, 255, 0.35)" },
  online: { dot: "#38e08c", ring: "rgba(56, 224, 140, 0.35)" },
  maintenance: { dot: "#ffc155", ring: "rgba(255, 193, 85, 0.35)" },
  offline: { dot: "#ff6b7a", ring: "rgba(255, 107, 122, 0.35)" },
};

/** Whether a station faces the viewer enough to draw, and to be clicked. */
export function stationIsShown(facing: number): boolean {
  return facing > STATION_MIN_FACING;
}

function drawStations(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  stations: readonly GroundStation[],
  statuses: ReadonlyMap<string, StationStatusKind>,
  showNames: boolean,
  selectedStationId: string | null,
) {
  context.font = STATION_LABEL_FONT;
  const labels: { x: number; y: number; width: number }[] = [];
  const overlaps = (x: number, y: number, width: number) =>
    labels.some(
      (label) => x < label.x + label.width && label.x < x + width && Math.abs(y - label.y) < 12,
    );
  for (const station of stations) {
    const point = projectAboveEarth(
      station.location.longitude_deg,
      station.location.latitude_deg,
      1,
      view,
    );
    if (!stationIsShown(point.facing)) continue;
    const colours = STATION_MARKER_COLOURS[statuses.get(station.id) ?? "unknown"];
    context.strokeStyle = colours.ring;
    context.lineWidth = 1.2;
    context.beginPath();
    context.arc(point.x, point.y, 7, 0, 2 * Math.PI);
    context.stroke();
    context.fillStyle = colours.dot;
    context.beginPath();
    context.arc(point.x, point.y, 3.5, 0, 2 * Math.PI);
    context.fill();
    if (station.id === selectedStationId) {
      // The selected pass's station gets the Border strong ring.
      context.strokeStyle = "rgba(150, 200, 255, 0.42)";
      context.lineWidth = 2;
      context.beginPath();
      context.arc(point.x, point.y, 11, 0, 2 * Math.PI);
      context.stroke();
    }
    if (showNames && point.facing > STATION_NAME_MIN_FACING) {
      const name = station.name.toUpperCase();
      const width = context.measureText(name).width;
      // Stations a few km apart would print their names on top of each other; the later one
      // moves down a line, as the mock does for Sofia and Plovdiv.
      const x = point.x + 9;
      const y = [point.y + 4, point.y + 17].find((candidate) => !overlaps(x, candidate, width));
      if (y === undefined) continue;
      labels.push({ x, y, width });
      context.fillStyle = "rgba(225, 242, 255, 0.85)";
      context.fillText(name, x, y);
    }
  }
}

/** A solid green line from each station in contact to the spacecraft, when both are in view. */
function drawContactLines(context: CanvasRenderingContext2D, view: GlobeView, scene: GlobeScene) {
  const { spacecraft } = scene;
  if (!spacecraft || spacecraft.stale) return;
  const radiusRatio = (EARTH_RADIUS_KM + spacecraft.altitudeKm) / EARTH_RADIUS_KM;
  const above = projectAboveEarth(
    spacecraft.longitudeDeg,
    spacecraft.latitudeDeg,
    radiusRatio,
    view,
  );
  if (!above.visible) return;
  context.strokeStyle = "rgba(56, 224, 140, 0.9)";
  context.lineWidth = 1.6;
  for (const station of scene.stations) {
    if (!scene.contacts.includes(station.id)) continue;
    const ground = projectAboveEarth(
      station.location.longitude_deg,
      station.location.latitude_deg,
      1,
      view,
    );
    if (!stationIsShown(ground.facing)) continue;
    context.beginPath();
    context.moveTo(ground.x, ground.y);
    context.lineTo(above.x, above.y);
    context.stroke();
  }
}

/** Draw the Earth as the mock does, with the stations and the spacecraft on it. */
export function drawGlobe(
  context: CanvasRenderingContext2D,
  size: { width: number; height: number },
  view: GlobeView,
  scene: GlobeScene,
) {
  const { layers } = scene;
  context.clearRect(0, 0, size.width, size.height);
  drawSphere(context, view);
  drawSurface(context, view, scene);
  if (layers.groundStations) {
    drawStations(
      context,
      view,
      scene.stations,
      scene.stationStatuses,
      layers.stationNames,
      scene.selectedPass?.stationId ?? null,
    );
    drawContactLines(context, view, scene);
  }
  if (layers.orbitPath && scene.ring) drawRing(context, view, scene.ring, scene.stale);
  if (scene.spacecraft) drawSpacecraft(context, view, scene.spacecraft);
}
