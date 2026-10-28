import { geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import type { FeatureCollection, MultiPolygon, Polygon } from "geojson";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import landTopology from "world-atlas/land-110m.json";

import { type GlobeView, projectAboveEarth } from "./projection";

/** The land outline, bundled with the app so the globe needs no network. */
const LAND = feature(
  landTopology as unknown as Topology<{ land: GeometryCollection }>,
  (landTopology as unknown as Topology<{ land: GeometryCollection }>).objects.land,
) as unknown as FeatureCollection<Polygon | MultiPolygon>;
const GRATICULE = geoGraticule10();

const EARTH_RADIUS_KM = 6378.137;
const LABEL_FONT = "600 11px Inter, system-ui, sans-serif";

/** The spacecraft as the globe draws it. */
export type GlobeSpacecraft = {
  longitudeDeg: number;
  latitudeDeg: number;
  altitudeKm: number;
  stale: boolean;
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

function drawSurface(context: CanvasRenderingContext2D, view: GlobeView) {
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

  context.beginPath();
  path(GRATICULE);
  context.strokeStyle = "rgba(180, 225, 255, 0.13)";
  context.lineWidth = 0.8;
  context.stroke();

  context.beginPath();
  path(LAND);
  context.fillStyle = "rgba(7, 38, 104, 0.62)";
  context.fill();
  context.strokeStyle = "rgba(170, 220, 255, 0.38)";
  context.lineWidth = 0.9;
  context.stroke();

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

/** Draw the Earth as the mock does, with the spacecraft on it when there is one. */
export function drawGlobe(
  context: CanvasRenderingContext2D,
  size: { width: number; height: number },
  view: GlobeView,
  spacecraft: GlobeSpacecraft | null,
) {
  context.clearRect(0, 0, size.width, size.height);
  drawSphere(context, view);
  drawSurface(context, view);
  if (spacecraft) drawSpacecraft(context, view, spacecraft);
}
