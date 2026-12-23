/**
 * Draw the sign-in page's globe once: `./manage.py run sh -c 'cd src/web && node
 * scripts/draw-sign-in-globe.mjs > src/session/globe.svg'`.
 *
 * It is a picture and not a live view: nobody is signed in, so nothing about the mission may show.
 */
import { readFileSync } from "node:fs";

import { geoGraticule10, geoOrthographic, geoPath } from "d3-geo";
import { feature, mesh } from "topojson-client";

const SIZE = 1000;
const RADIUS = 470;
/** Points closer than this to the last one drawn are left out; the picture is under 1000 px. */
const CLOSEST_PX = 0.9;
/** Islands smaller than this across are left out. */
const SMALLEST_PX = 2.5;

const INCLINATION_DEG = 97.4;
const PERIOD_MIN = 94.6;
const EARTH_TURNS_DEG_PER_MIN = 0.2507;
const PASSES_EQUATOR_AT_DEG = 32;
/** The spacecraft stands just south of Plana. */
const SPACECRAFT_AT_MIN = 11;

const atlas = JSON.parse(readFileSync("node_modules/world-atlas/countries-50m.json", "utf8"));
const projection = geoOrthographic()
  .scale(RADIUS)
  .translate([SIZE / 2, SIZE / 2])
  .rotate([-24, -20])
  .clipAngle(90)
  .precision(0.3);

/** Write a shape as path data, without the points and islands too small to see. */
function draw(shape) {
  const parts = [];
  let points = [];
  const add = (x, y) => {
    const last = points.at(-1);
    if (!last || Math.hypot(x - last[0], y - last[1]) >= CLOSEST_PX) points.push([x, y]);
  };
  const end = (closed) => {
    const across = (axis) =>
      Math.max(...points.map((p) => p[axis])) - Math.min(...points.map((p) => p[axis]));
    if (points.length > 1 && Math.max(across(0), across(1)) >= SMALLEST_PX) {
      const [first, ...rest] = points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`);
      parts.push(`M${first}L${rest.join(" ")}${closed ? "Z" : ""}`);
    }
    points = [];
  };
  geoPath(projection, {
    moveTo: (x, y) => {
      end(false);
      add(x, y);
    },
    lineTo: add,
    closePath: () => end(true),
    arc: () => {},
  })(shape);
  end(false);
  return parts.join("");
}

const RAD = Math.PI / 180;
/** Where the spacecraft is over the ground, `minutes` after it crosses the equator northward. */
function groundPoint(minutes) {
  const along = (minutes / PERIOD_MIN) * 2 * Math.PI;
  const inclination = INCLINATION_DEG * RAD;
  const east = Math.atan2(Math.cos(inclination) * Math.sin(along), Math.cos(along)) / RAD;
  return [
    east + PASSES_EQUATOR_AT_DEG - EARTH_TURNS_DEG_PER_MIN * minutes,
    Math.asin(Math.sin(inclination) * Math.sin(along)) / RAD,
  ];
}

function line(from, to, step, point) {
  const coordinates = [];
  for (let at = from; at < to; at += step) coordinates.push(point(at));
  coordinates.push(point(to));
  return draw({ type: "LineString", coordinates });
}

const land = draw(feature(atlas, atlas.objects.land));
const borders = draw(mesh(atlas, atlas.objects.countries, (one, other) => one !== other));
const equator = line(-180, 180, 2, (longitude) => [longitude, 0]);
const flown = line(-PERIOD_MIN / 2, SPACECRAFT_AT_MIN, 0.25, groundPoint);
const ahead = line(SPACECRAFT_AT_MIN, PERIOD_MIN / 2, 0.25, groundPoint);
const [x, y] = projection(groundPoint(SPACECRAFT_AT_MIN)).map((value) => value.toFixed(1));
const middle = SIZE / 2;

process.stdout
  .write(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${SIZE} ${SIZE}" fill="none" stroke-linecap="round" stroke-linejoin="round">
<circle cx="${middle}" cy="${middle}" r="${RADIUS}" fill="#080d16"/>
<path d="${draw(geoGraticule10())}" stroke="#b4e1ff" stroke-opacity=".055" stroke-width=".8"/>
<path d="${land}" fill="#0f1a2a" stroke="#aadcff" stroke-opacity=".42"/>
<path d="${borders}" stroke="#aadcff" stroke-opacity=".13" stroke-width=".7"/>
<path d="${equator}" stroke="#e8f3ff" stroke-opacity=".35" stroke-width="1.2"/>
<circle cx="${middle}" cy="${middle}" r="${RADIUS}" stroke="#e8f3ff" stroke-opacity=".8" stroke-width="2"/>
<path d="${flown}" stroke="#6cc4ff" stroke-opacity=".35" stroke-width="3"/>
<path d="${ahead}" stroke="#6cc4ff" stroke-width="3"/>
<circle cx="${x}" cy="${y}" r="15" fill="#080d16"/>
<circle cx="${x}" cy="${y}" r="10" fill="#e8f3ff"/>
</svg>
`);
