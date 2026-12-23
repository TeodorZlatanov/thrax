import { geoCircle, geoDistance, geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import landTopology from "world-atlas/land-110m.json";

import type { GroundStation } from "../flightDynamicsApi";
import type { LayerSettings } from "../layers";
import { SPACECRAFT_COLOURS } from "../../mission/fleetApi";
import type { StationStatusKind } from "../../stations/stationStatus";
import { COUNTRY_BORDERS, COUNTRY_LABEL_POINTS } from "./countries";
import {
  type CountryLabelCandidate,
  type ScreenBox,
  chooseCountryLabels,
  roomyCountryNames,
} from "./countryLabels";
import { type GlobeView, projectAboveEarth } from "./projection";
import type { Ring, SplitTrack, TrackRun } from "./track";

/** The land outline, bundled with the app so the globe needs no network. */
const LAND = feature(
  landTopology as unknown as Topology<{ land: GeometryCollection }>,
  (landTopology as unknown as Topology<{ land: GeometryCollection }>).objects.land,
) as unknown as FeatureCollection<Polygon | MultiPolygon>;
const GRATICULE = geoGraticule10();

const EARTH_RADIUS_KM = 6378.137;
// A scene is under 20 km across, a pixel or two even zoomed in, so each also gets a marker.
const FOOTPRINT_MARKER_PX = 8;
const LABEL_FONT = "600 11px Inter, system-ui, sans-serif";
const STATION_LABEL_FONT = "600 10px Inter, system-ui, sans-serif";
const COUNTRY_LABEL_FONT = "500 10px Inter, system-ui, sans-serif";
// Room kept clear around a country name, so it doesn't touch a neighbour's.
const COUNTRY_LABEL_PADDING = 2;
// The mock hides a station just before the limb, and its name a little earlier.
const STATION_MIN_FACING = 0.05;
const STATION_NAME_MIN_FACING = 0.25;
// Country names near the limb would crowd together as the land foreshortens.
const COUNTRY_NAME_MIN_FACING = 0.25;
// Names fixed to a turning globe fade in between these, before the land foreshortens too much.
const STEADY_NAME_FACING = { from: 0.4, to: 0.65 };
const STALE_COLOUR = "#ffc155";
// The other spacecraft's footprints are this much fainter than the Active one's.
const OTHER_FOOTPRINT_STRENGTH = 0.45;
/** How an orbit's trail fades, from just behind the spacecraft back round to it. */
type Trail = { brightest: number; faintest: number; width: number };
const ACTIVE_TRAIL: Trail = { brightest: 1, faintest: 0.12, width: 2 };
// Thinner and even all the way round, so it can be followed without competing with the Active one's.
const OTHER_TRAIL: Trail = { brightest: 0.45, faintest: 0.45, width: 1.4 };

/** "#ff9edb" as "255, 158, 219", for a colour with an opacity. */
function channels(hex: string): string {
  return [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)).join(", ");
}

/** The spacecraft as the globe draws it. */
export type GlobeSpacecraft = {
  /** Its name tag; null draws none. */
  name: string | null;
  /** Its colour as "#rrggbb", which its marker, tag and orbit share. */
  colour: string;
  longitudeDeg: number;
  latitudeDeg: number;
  altitudeKm: number;
  footprintRadiusDeg: number;
  stale: boolean;
};

/** A spacecraft beside the Active one: quieter, with its ground track only while it is pointed at. */
export type GlobeOtherSpacecraft = {
  noradId: number;
  spacecraft: GlobeSpacecraft;
  ring: Ring | null;
  track: SplitTrack | null;
  pointedAt: boolean;
};

/** Where the Sun is overhead, in degrees. */
export type GlobeSun = { latitudeDeg: number; longitudeDeg: number };

/** Everything the globe draws besides the Earth itself. */
export type GlobeScene = {
  spacecraft: GlobeSpacecraft | null;
  /** The other flying spacecraft; none on S16. */
  others: readonly GlobeOtherSpacecraft[];
  track: SplitTrack | null;
  ring: Ring | null;
  /** Whether the track and ring are from a Flight Dynamics that has stopped answering. */
  stale: boolean;
  sun: GlobeSun | null;
  stations: readonly GroundStation[];
  /** Each station's Station status by id; a station missing from it is drawn as unknown. */
  stationStatuses: ReadonlyMap<string, StationStatusKind>;
  layers: LayerSettings;
  /**
   * Draw only the country names with room for themselves, each fixed to its land, for a globe that
   * keeps turning. Otherwise more are drawn, each moved aside as the view needs, which would jump.
   */
  steadyCountryNames?: boolean;
  /** The ids of the stations in a pass right now. */
  contacts: readonly string[];
  /** The pass expanded in the pass panel: its station and its ground track from AOS to LOS. */
  selectedPass: GlobeSelectedPass | null;
  /** The Images of the last 24 hours, the one chosen on S15 drawn brighter. */
  footprints: readonly GlobeFootprint[];
  /** The uplinked captures still to come, at their Areas of Interest. */
  plannedCaptures: readonly GlobePlannedCapture[];
};

/** A capture still to come: where, and its label, "SOFIA 08:38". */
export type GlobePlannedCapture = { longitudeDeg: number; latitudeDeg: number; label: string };

/** An Image's footprint as the globe draws it: its outline as [lon, lat], and whether it is chosen. */
export type GlobeFootprint = {
  number: number;
  outline: [number, number][];
  centre: [number, number];
  chosen: boolean;
};

/** A pass to highlight: its id, its station, and the points under the spacecraft as [lon, lat]. */
export type GlobeSelectedPass = {
  id: string;
  stationId: string;
  track: [number, number][];
  /** Its spacecraft's colour; the Accent colour without one. */
  colour?: string;
};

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

  if (layers.countryBorders) {
    context.beginPath();
    path(COUNTRY_BORDERS);
    context.strokeStyle = "rgba(170, 220, 255, 0.22)";
    context.lineWidth = 0.6;
    context.stroke();
  }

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

  const drawTrack = (track: SplitTrack, hex: string) => {
    const colour = channels(hex);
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
    drawRuns(track.past, 0.18);
    drawRuns(track.future, 0.4);
  };
  if (layers.groundTrack) {
    for (const other of scene.others) {
      if (other.pointedAt && other.track) drawTrack(other.track, other.spacecraft.colour);
    }
    if (scene.track) {
      const own = scene.spacecraft?.colour ?? SPACECRAFT_COLOURS.white;
      drawTrack(scene.track, scene.stale ? STALE_COLOUR : own);
    }
  }

  if (layers.groundTrack && scene.selectedPass) {
    context.lineWidth = 2;
    context.beginPath();
    path({ type: "LineString", coordinates: scene.selectedPass.track });
    context.strokeStyle = scene.selectedPass.colour ?? "#6cc4ff";
    context.stroke();
  }

  const drawFootprint = (spacecraft: GlobeSpacecraft, strength: number) => {
    const colour = channels(spacecraft.stale ? STALE_COLOUR : spacecraft.colour);
    const footprint = geoCircle()
      .center([spacecraft.longitudeDeg, spacecraft.latitudeDeg])
      .radius(spacecraft.footprintRadiusDeg)();
    context.beginPath();
    path(footprint);
    context.fillStyle = `rgba(${colour}, ${0.1 * strength})`;
    context.fill();
    context.setLineDash([3, 4]);
    context.strokeStyle = `rgba(${colour}, ${0.6 * strength})`;
    context.lineWidth = 1;
    context.stroke();
    context.setLineDash([]);
  };
  if (layers.footprint) {
    for (const other of scene.others) {
      drawFootprint(other.spacecraft, other.pointedAt ? 1 : OTHER_FOOTPRINT_STRENGTH);
    }
    if (scene.spacecraft) drawFootprint(scene.spacecraft, 1);
  }

  if (layers.images) {
    const facing: [number, number] = [view.centreLongitude, view.centreLatitude];
    for (const each of scene.footprints) {
      // The design brief's footprint: Accent at 60%, and full Accent when chosen on S15.
      context.strokeStyle = each.chosen ? "rgba(108, 196, 255, 1)" : "rgba(108, 196, 255, 0.6)";
      context.lineWidth = each.chosen ? 2 : 1.2;
      context.beginPath();
      path({ type: "LineString", coordinates: each.outline });
      context.stroke();
      const centre = projection(each.centre);
      if (centre && geoDistance(each.centre, facing) < Math.PI / 2) {
        const half = (each.chosen ? FOOTPRINT_MARKER_PX + 4 : FOOTPRINT_MARKER_PX) / 2;
        context.strokeRect(centre[0] - half, centre[1] - half, 2 * half, 2 * half);
      }
    }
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

/** Where the spacecraft and its name tag land on the canvas, when the viewer can see it. */
type SpacecraftPlacement = {
  x: number;
  y: number;
  named: { label: string; tag: ScreenBox } | null;
};

function placeSpacecraft(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  spacecraft: GlobeSpacecraft,
): SpacecraftPlacement | null {
  const radiusRatio = (EARTH_RADIUS_KM + spacecraft.altitudeKm) / EARTH_RADIUS_KM;
  const point = projectAboveEarth(
    spacecraft.longitudeDeg,
    spacecraft.latitudeDeg,
    radiusRatio,
    view,
  );
  if (!point.visible) return null;
  if (spacecraft.name === null) return { x: point.x, y: point.y, named: null };
  const label = spacecraft.stale ? `${spacecraft.name} · stale` : spacecraft.name;
  context.font = LABEL_FONT;
  const left = point.x + 14;
  const top = point.y - 30;
  const width = context.measureText(label).width + 14;
  return {
    x: point.x,
    y: point.y,
    named: { label, tag: { left, top, right: left + width, bottom: top + 20 } },
  };
}

function drawTag(
  context: CanvasRenderingContext2D,
  tag: ScreenBox,
  text: string,
  { stale, colour }: Pick<GlobeSpacecraft, "stale" | "colour">,
) {
  context.font = LABEL_FONT;
  context.fillStyle = "rgba(8, 30, 70, 0.8)";
  context.strokeStyle = `rgba(${channels(stale ? STALE_COLOUR : colour)}, 0.65)`;
  context.lineWidth = 1;
  context.beginPath();
  context.roundRect(tag.left, tag.top, tag.right - tag.left, tag.bottom - tag.top, 5);
  context.fill();
  context.stroke();
  context.fillStyle = stale ? STALE_COLOUR : colour;
  context.fillText(text, tag.left + 7, tag.top + 14);
}

function drawSpacecraft(
  context: CanvasRenderingContext2D,
  point: SpacecraftPlacement,
  spacecraft: GlobeSpacecraft,
  size: "active" | "other" = "active",
) {
  // Stale data is amber in the design brief.
  const colour = spacecraft.stale ? STALE_COLOUR : spacecraft.colour;
  const glowColour = channels(colour);
  const reach = size === "active" ? 22 : 12;
  const glow = context.createRadialGradient(point.x, point.y, 0, point.x, point.y, reach);
  glow.addColorStop(0, `rgba(${glowColour}, 0.9)`);
  glow.addColorStop(0.25, `rgba(${glowColour}, 0.5)`);
  glow.addColorStop(1, `rgba(${glowColour}, 0)`);
  context.fillStyle = glow;
  context.beginPath();
  context.arc(point.x, point.y, reach, 0, 2 * Math.PI);
  context.fill();
  context.fillStyle = colour;
  context.beginPath();
  context.arc(point.x, point.y, size === "active" ? 4.5 : 3, 0, 2 * Math.PI);
  context.fill();
  if (point.named) drawTag(context, point.named.tag, point.named.label, spacecraft);
}

function drawRing(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  ring: Ring,
  colour: string,
  trail: Trail = ACTIVE_TRAIL,
) {
  const at = (index: number) => {
    const point = ring.points[index];
    const radiusRatio = (EARTH_RADIUS_KM + point.altitudeKm) / EARTH_RADIUS_KM;
    return projectAboveEarth(point.longitudeDeg, point.latitudeDeg, radiusRatio, view);
  };
  const line = channels(colour);
  if (trail.brightest === trail.faintest) {
    // An even trail is one line, drawn at once: a stroke for each step is slow for a whole fleet.
    context.beginPath();
    let joined = false;
    for (let index = 0; index < ring.points.length; index++) {
      const point = at(index);
      if (point.visible && joined) context.lineTo(point.x, point.y);
      else if (point.visible) context.moveTo(point.x, point.y);
      joined = point.visible;
    }
    context.strokeStyle = `rgba(${line}, ${trail.brightest * 0.25})`;
    context.lineWidth = 7;
    context.stroke();
    context.strokeStyle = `rgba(${line}, ${trail.brightest})`;
    context.lineWidth = trail.width;
    context.stroke();
    return;
  }
  // The last point is one period on, back where the ring started, so it closes the loop.
  const steps = ring.points.length - 1;
  // The mock's trail: brightest just behind the spacecraft, fading back round the orbit.
  let previous = at(ring.trailStart);
  for (let back = 1; back <= steps; back++) {
    const index = (((ring.trailStart - back) % steps) + steps) % steps;
    const current = at(back === steps ? ring.trailStart : index);
    if (previous.visible && current.visible) {
      const alpha =
        trail.faintest + (trail.brightest - trail.faintest) * Math.pow(1 - back / steps, 2.4);
      context.beginPath();
      context.moveTo(previous.x, previous.y);
      context.lineTo(current.x, current.y);
      context.strokeStyle = `rgba(${line}, ${alpha * 0.25})`;
      context.lineWidth = 7;
      context.stroke();
      context.strokeStyle = `rgba(${line}, ${alpha})`;
      context.lineWidth = trail.width;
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

/** A station drawn on the globe: its dot's position, and its name's when the name fits. */
type StationPlacement = {
  station: GroundStation;
  x: number;
  y: number;
  name: { text: string; x: number; y: number; box: ScreenBox } | null;
};

function placeStations(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  stations: readonly GroundStation[],
  showNames: boolean,
): StationPlacement[] {
  context.font = STATION_LABEL_FONT;
  const labels: { x: number; y: number; width: number }[] = [];
  const overlaps = (x: number, y: number, width: number) =>
    labels.some(
      (label) => x < label.x + label.width && label.x < x + width && Math.abs(y - label.y) < 12,
    );
  const placements: StationPlacement[] = [];
  for (const station of stations) {
    const point = projectAboveEarth(
      station.location.longitude_deg,
      station.location.latitude_deg,
      1,
      view,
    );
    if (!stationIsShown(point.facing)) continue;
    const placement: StationPlacement = { station, x: point.x, y: point.y, name: null };
    placements.push(placement);
    if (!showNames || point.facing <= STATION_NAME_MIN_FACING) continue;
    const text = station.name.toUpperCase();
    const width = context.measureText(text).width;
    // Stations a few km apart would print their names on top of each other; the later one
    // moves down a line, as the mock does for Sofia and Plovdiv.
    const x = point.x + 9;
    const y = [point.y + 4, point.y + 17].find((candidate) => !overlaps(x, candidate, width));
    if (y === undefined) continue;
    labels.push({ x, y, width });
    // The box runs from the 10 px name's cap height down to its descenders.
    placement.name = { text, x, y, box: { left: x, top: y - 9, right: x + width, bottom: y + 3 } };
  }
  return placements;
}

function drawStations(
  context: CanvasRenderingContext2D,
  placements: readonly StationPlacement[],
  statuses: ReadonlyMap<string, StationStatusKind>,
  selectedStationId: string | null,
) {
  context.font = STATION_LABEL_FONT;
  for (const { station, x, y, name } of placements) {
    const colours = STATION_MARKER_COLOURS[statuses.get(station.id) ?? "unknown"];
    context.strokeStyle = colours.ring;
    context.lineWidth = 1.2;
    context.beginPath();
    context.arc(x, y, 7, 0, 2 * Math.PI);
    context.stroke();
    context.fillStyle = colours.dot;
    context.beginPath();
    context.arc(x, y, 3.5, 0, 2 * Math.PI);
    context.fill();
    if (station.id === selectedStationId) {
      // The selected pass's station gets the Border strong ring.
      context.strokeStyle = "rgba(150, 200, 255, 0.42)";
      context.lineWidth = 2;
      context.beginPath();
      context.arc(x, y, 11, 0, 2 * Math.PI);
      context.stroke();
    }
    if (name) {
      context.fillStyle = "rgba(225, 242, 255, 0.85)";
      context.fillText(name.text, name.x, name.y);
    }
  }
}

/** A square of half-width `half` around a point, for keeping country names off a marker. */
function boxAround(x: number, y: number, half: number): ScreenBox {
  return { left: x - half, top: y - half, right: x + half, bottom: y + half };
}

/**
 * Draw the names of the countries on the side facing the viewer. A smaller country's name that
 * would overlap a larger one's or one of the `blocked` boxes moves a line aside, or is left out.
 */
function drawCountryNames(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  blocked: readonly ScreenBox[],
) {
  context.font = COUNTRY_LABEL_FONT;
  const candidates: CountryLabelCandidate[] = [];
  for (const country of COUNTRY_LABEL_POINTS) {
    const point = projectAboveEarth(country.longitudeDeg, country.latitudeDeg, 1, view);
    if (point.facing <= COUNTRY_NAME_MIN_FACING) continue;
    const halfWidth = context.measureText(country.name).width / 2 + COUNTRY_LABEL_PADDING;
    const halfHeight = 6 + COUNTRY_LABEL_PADDING;
    candidates.push({
      name: country.name,
      x: point.x,
      y: point.y,
      box: {
        left: point.x - halfWidth,
        top: point.y - halfHeight,
        right: point.x + halfWidth,
        bottom: point.y + halfHeight,
      },
      areaSteradians: country.areaSteradians,
    });
  }
  context.save();
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillStyle = "rgba(225, 242, 255, 0.55)";
  for (const label of chooseCountryLabels(candidates, blocked)) {
    context.fillText(label.name, label.x, label.y);
  }
  context.restore();
}

/** Draw the country names that never touch another, wherever the globe has turned to. */
function drawSteadyCountryNames(context: CanvasRenderingContext2D, view: GlobeView) {
  context.save();
  context.font = COUNTRY_LABEL_FONT;
  context.textAlign = "center";
  context.textBaseline = "middle";
  const widthOf = (name: string) => context.measureText(name).width;
  for (const country of roomyCountryNames(COUNTRY_LABEL_POINTS, view.radius, widthOf)) {
    const point = projectAboveEarth(country.longitudeDeg, country.latitudeDeg, 1, view);
    const { from, to } = STEADY_NAME_FACING;
    const shown = Math.min((point.facing - from) / (to - from), 1);
    if (shown <= 0) continue;
    context.fillStyle = `rgba(225, 242, 255, ${0.55 * shown})`;
    context.fillText(country.name, point.x, point.y);
  }
  context.restore();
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
  const stations = layers.groundStations
    ? placeStations(context, view, scene.stations, layers.stationNames)
    : [];
  const spacecraft = scene.spacecraft && placeSpacecraft(context, view, scene.spacecraft);
  const others = scene.others.map((each) => ({
    ...each,
    placed: placeSpacecraft(context, view, each.spacecraft),
  }));
  if (layers.countryNames && scene.steadyCountryNames) drawSteadyCountryNames(context, view);
  else if (layers.countryNames) {
    const blocked: ScreenBox[] = stations.flatMap((station) => [
      boxAround(station.x, station.y, 8),
      ...(station.name ? [station.name.box] : []),
    ]);
    for (const placed of [spacecraft, ...others.map((each) => each.placed)]) {
      if (placed) blocked.push(boxAround(placed.x, placed.y, 8));
      if (placed?.named) blocked.push(placed.named.tag);
    }
    drawCountryNames(context, view, blocked);
  }
  if (layers.groundStations) {
    drawStations(context, stations, scene.stationStatuses, scene.selectedPass?.stationId ?? null);
    drawContactLines(context, view, scene);
  }
  if (layers.plannedCaptures) drawPlannedCaptures(context, view, scene.plannedCaptures);
  if (layers.orbitPath) {
    for (const { ring, spacecraft: other, pointedAt } of others) {
      if (!ring) continue;
      const colour = other.stale ? STALE_COLOUR : other.colour;
      drawRing(context, view, ring, colour, pointedAt ? ACTIVE_TRAIL : OTHER_TRAIL);
    }
    if (scene.ring) {
      const own = scene.spacecraft?.colour ?? SPACECRAFT_COLOURS.white;
      drawRing(context, view, scene.ring, scene.stale ? STALE_COLOUR : own);
    }
  }
  for (const { placed, spacecraft: other } of others) {
    if (placed) drawSpacecraft(context, placed, other, "other");
  }
  if (scene.spacecraft && spacecraft) drawSpacecraft(context, spacecraft, scene.spacecraft);
}

/** A ring at each planned capture in Text muted, dashed as it isn't taken yet, with its label. */
function drawPlannedCaptures(
  context: CanvasRenderingContext2D,
  view: GlobeView,
  captures: readonly GlobePlannedCapture[],
) {
  context.font = STATION_LABEL_FONT;
  context.strokeStyle = "rgba(225, 242, 255, 0.55)";
  context.fillStyle = "rgba(225, 242, 255, 0.55)";
  context.lineWidth = 1.2;
  context.setLineDash([2, 2]);
  for (const each of captures) {
    const point = projectAboveEarth(each.longitudeDeg, each.latitudeDeg, 1, view);
    if (!stationIsShown(point.facing)) continue;
    context.beginPath();
    context.arc(point.x, point.y, 6, 0, 2 * Math.PI);
    context.stroke();
    context.fillText(each.label, point.x + 10, point.y + 3);
  }
  context.setLineDash([]);
}
