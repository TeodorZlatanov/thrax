import * as THREE from "three";

import type { Place } from "../pictureApi";
import type { NamedCountry, NameSpot } from "./countries";
import type { SpacecraftModel3d } from "./spacecraftModel";
import type { SceneFrame } from "./SpacecraftScene";

type Point = readonly [number, number];
type Box = readonly [number, number, number, number];

/** What the scene's words and arrows are placed by. */
export type LabelView = {
  frame: SceneFrame;
  sun: THREE.Vector3 | null;
  up: THREE.Vector3;
  /** Where the arrays face; null with no spacecraft. */
  arrays: THREE.Vector3 | null;
  onGround: (latitudeDeg: number, longitudeDeg: number, radius?: number) => THREE.Vector3;
  /** Null with no spacecraft in the picture, as through its own imager. */
  craft: { model: SpacecraftModel3d; quaternion: THREE.Quaternion } | null;
  /**
   * Through the imager: half the swath, in pixels, whether an Image is being taken, and the place
   * in the middle, or null past the Earth.
   */
  swath: { half: number; capturing: boolean; middle: Place | null } | null;
  camera: THREE.PerspectiveCamera;
  farCamera: THREE.PerspectiveCamera;
  size: { width: number; height: number; scale: number };
  nowMs: number;
};

const CHOOSE_EVERY_MS = 250;
const FADE_MS = 200;
/** Lower than this over a place's horizon, its name would lie flat along the Earth's edge. */
const LOWEST = 0.16;
const ARROWS = {
  sun: "rgba(255,246,224,.95)",
  earth: "rgba(108,196,255,.85)",
  arrays: "rgba(232,243,255,.55)",
};

/** The convex outline of some points. */
function hullOf(points: Point[]): Point[] {
  const sorted = points.toSorted((a, b) => a[0] - b[0] || a[1] - b[1]);
  const half = (list: Point[]) => {
    const out: Point[] = [];
    for (const point of list) {
      while (out.length > 1) {
        const [a, b] = [out[out.length - 2], out[out.length - 1]];
        if ((b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0]) > 0) break;
        out.pop();
      }
      out.push(point);
    }
    return out.slice(0, -1);
  };
  return [...half(sorted), ...half(sorted.toReversed())];
}

/** Whether a box touches a convex shape: they do unless some edge's direction separates them. */
function touches(hull: readonly Point[], [left, top, right, bottom]: Box): boolean {
  const corners: Point[] = [
    [left, top],
    [right, top],
    [right, bottom],
    [left, bottom],
  ];
  const directions: Point[] = [
    [1, 0],
    [0, 1],
    ...hull.map((point, index): Point => {
      const next = hull[(index + 1) % hull.length];
      return [next[1] - point[1], point[0] - next[0]];
    }),
  ];
  return directions.every(([x, y]) => {
    const along = (points: readonly Point[]) => points.map((point) => point[0] * x + point[1] * y);
    const [shape, box] = [along(hull), along(corners)];
    return Math.max(...shape) >= Math.min(...box) && Math.max(...box) >= Math.min(...shape);
  });
}

/** Room for an arrow's head and its name past its tip. */
const TIP_ROOM = 28;

function inside([x, y]: Point, { width, height }: LabelView["size"]): boolean {
  return x > TIP_ROOM && x < width - TIP_ROOM && y > TIP_ROOM && y < height - TIP_ROOM;
}

const overlap = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

type ShownName = { spot: NameSpot; wanted: boolean; opacity: number };

/** The words and arrows over the scene, on their own clear canvas. */
export class Labels {
  private readonly canvas: HTMLCanvasElement;
  private readonly countries: readonly NamedCountry[];
  private readonly still: boolean;
  private readonly names = new Map<string, ShownName>();
  private chosenAtMs = 0;
  private drawnAtMs = 0;

  constructor(canvas: HTMLCanvasElement, countries: readonly NamedCountry[], still: boolean) {
    this.canvas = canvas;
    this.countries = countries;
    this.still = still;
  }

  /** Show nothing. */
  clear() {
    this.canvas.getContext("2d")?.reset();
  }

  draw(view: LabelView) {
    const { width, height, scale } = view.size;
    const [pixelsWide, pixelsHigh] = [Math.round(width * scale), Math.round(height * scale)];
    if (this.canvas.width !== pixelsWide || this.canvas.height !== pixelsHigh) {
      this.canvas.width = pixelsWide;
      this.canvas.height = pixelsHigh;
    }
    const draw = this.canvas.getContext("2d");
    if (!draw) return;
    draw.setTransform(1, 0, 0, 1, 0, 0);
    draw.clearRect(0, 0, pixelsWide, pixelsHigh);
    draw.setTransform(scale, 0, 0, scale, 0, 0);
    draw.lineJoin = "round";
    draw.lineCap = "round";
    const covered = this.coveredByWords();
    if (view.frame.moment) {
      this.drawNames(draw, view, covered);
      this.drawStations(draw, view, covered);
    }
    if (view.swath) this.drawSwath(draw, view, view.swath);
    else this.drawArrows(draw, view, covered);
  }

  /** The scene an Image taken now would cover, with short lines leading to it. */
  private drawSwath(
    draw: CanvasRenderingContext2D,
    view: LabelView,
    { half, capturing, middle }: NonNullable<LabelView["swath"]>,
  ) {
    const { width, height } = view.size;
    const [x, y] = [width / 2, height / 2];
    const thickness = capturing ? 2.5 : 1.5;
    // A dark line under each bright one, for deserts and ice.
    const under = "rgba(3,12,34,.55)";
    for (const [colour, wider] of [
      [under, 2.5],
      [capturing ? "#fff" : "#6cc4ff", 0],
    ] as const) {
      draw.strokeStyle = colour;
      draw.lineWidth = thickness + wider;
      draw.strokeRect(x - half, y - half, 2 * half, 2 * half);
    }
    draw.beginPath();
    for (const [towardsX, towardsY] of [
      [-1, 0],
      [1, 0],
      [0, -1],
      [0, 1],
    ]) {
      const [near, far] = [half + 6, half + 30];
      draw.moveTo(x + towardsX * near, y + towardsY * near);
      draw.lineTo(x + towardsX * far, y + towardsY * far);
    }
    for (const [colour, line] of [
      [under, 3],
      ["rgba(108,196,255,.7)", 1],
    ] as const) {
      draw.strokeStyle = colour;
      draw.lineWidth = line;
      draw.stroke();
    }
    if (middle) this.drawNorth(draw, view, middle, half + 44);
    if (capturing) {
      this.write(draw, "CAPTURING", [x + half + 12, y - half], { align: "left", size: 11 });
    }
  }

  /** The way north from the middle, since the picture turns with the spacecraft. */
  private drawNorth(draw: CanvasRenderingContext2D, view: LabelView, middle: Place, away: number) {
    const at = (latitudeDeg: number) =>
      this.project(view.onGround(latitudeDeg, middle.longitudeDeg), view.farCamera, view.size);
    const [here, northwards] = [at(middle.latitudeDeg), at(middle.latitudeDeg + 0.05)];
    if (!here || !northwards) return;
    const [x, y] = [northwards[0] - here[0], northwards[1] - here[1]];
    const length = Math.hypot(x, y);
    if (length < 0.1) return;
    const { width, height } = view.size;
    this.write(draw, "N", [width / 2 + (x / length) * away, height / 2 + (y / length) * away], {
      align: "center",
      size: 12,
    });
  }

  /** Where the card's own words lie, so nothing is written under them. */
  private coveredByWords(): Box[] {
    const origin = this.canvas.getBoundingClientRect();
    const words = this.canvas.parentElement?.querySelectorAll("[data-over-scene]") ?? [];
    return Array.from(words, (word): Box => {
      const { left, top, right, bottom } = word.getBoundingClientRect();
      return [
        left - origin.left - 6,
        top - origin.top - 4,
        right - origin.left + 6,
        bottom - origin.top + 4,
      ];
    });
  }

  private project(
    point: THREE.Vector3,
    camera: THREE.Camera,
    { width, height }: LabelView["size"],
  ) {
    const { x, y, z } = point.clone().project(camera);
    // Behind the camera a point projects mirrored.
    if (z > 1 || z < -1) return null;
    return [((x + 1) * width) / 2, ((1 - y) * height) / 2] as const;
  }

  /** A place on the screen with how high it stands over its own horizon, or null out of sight. */
  private onScreen(view: LabelView, spot: NameSpot) {
    const point = view.onGround(spot.latitudeDeg, spot.longitudeDeg);
    const eye = view.farCamera.position;
    const height = (point.dot(eye) / point.length() - point.length()) / point.distanceTo(eye);
    if (height < 0) return null;
    const at = this.project(point, view.farCamera, view.size);
    return at && { at, height };
  }

  private craftHulls({ craft, camera, size }: LabelView): Point[][] {
    if (!craft) return [];
    return craft.model.parts.map(({ size: [x, y, z], at }) => {
      const corners: Point[] = [];
      for (const i of [-0.5, 0.5]) {
        for (const j of [-0.5, 0.5]) {
          for (const k of [-0.5, 0.5]) {
            const corner = new THREE.Vector3(i * x, j * y, k * z).add(at);
            const point = this.project(corner.applyQuaternion(craft.quaternion), camera, size);
            if (point) corners.push(point);
          }
        }
      }
      return hullOf(corners);
    });
  }

  /** Choose which names to show and where, a few times a second; between, they follow the ground. */
  private chooseNames(draw: CanvasRenderingContext2D, view: LabelView, covered: readonly Box[]) {
    const { width, height } = view.size;
    const taken: Box[] = [...covered];
    const hulls = this.craftHulls(view);
    for (const station of view.frame.stations) {
      const place = this.onScreen(view, station);
      if (!place) continue;
      const [x, y] = place.at;
      taken.push([x - 6, y - 8, x + 9 + station.name.length * 6.2, y + 8]);
    }
    for (const name of this.names.values()) name.wanted = false;
    draw.font = "500 11px Inter, sans-serif";
    for (const country of this.countries) {
      const half = draw.measureText(country.name).width / 2 + 4;
      const before = this.names.get(country.name);
      const free = (spot: NameSpot) => {
        const place = this.onScreen(view, spot);
        if (!place || place.height < LOWEST) return false;
        const [x, y] = place.at;
        if (x < half + 6 || x > width - half - 6 || y < 14 || y > height - 12) return false;
        const box: Box = [x - half, y - 9, x + half, y + 9];
        if (taken.some((other) => overlap(other, box))) return false;
        if (hulls.some((hull) => touches(hull, box))) return false;
        taken.push(box);
        return true;
      };
      // Where it already stands comes first, so names don't hop about.
      const spots = before ? [before.spot, ...country.spots] : country.spots;
      const spot = spots.find(free);
      if (!spot) continue;
      if (before?.spot === spot) before.wanted = true;
      else this.names.set(country.name, { spot, wanted: true, opacity: 0 });
    }
  }

  private drawNames(draw: CanvasRenderingContext2D, view: LabelView, covered: readonly Box[]) {
    if (view.nowMs - this.chosenAtMs > CHOOSE_EVERY_MS) {
      this.chosenAtMs = view.nowMs;
      this.chooseNames(draw, view, covered);
    }
    const elapsed = Math.min(100, view.nowMs - this.drawnAtMs);
    this.drawnAtMs = view.nowMs;
    draw.textAlign = "center";
    draw.textBaseline = "middle";
    for (const [name, shown] of this.names) {
      const step = ((shown.wanted ? 1 : -1) * elapsed) / FADE_MS;
      shown.opacity = this.still
        ? Number(shown.wanted)
        : Math.min(1, Math.max(0, shown.opacity + step));
      if (!shown.wanted && shown.opacity === 0) {
        this.names.delete(name);
        continue;
      }
      const place = this.onScreen(view, shown.spot);
      if (!place) continue;
      const here = name === view.frame.below;
      const opacity = shown.opacity * Math.min(1, (place.height - LOWEST) / 0.12 + 0.55);
      draw.font = `${here ? 600 : 500} ${here ? 12 : 11}px Inter, sans-serif`;
      draw.lineWidth = 3;
      draw.strokeStyle = `rgba(3,12,34,${0.6 * opacity})`;
      draw.strokeText(name, ...place.at);
      draw.fillStyle = `rgba(225,242,255,${(here ? 1 : 0.8) * opacity})`;
      draw.fillText(name, ...place.at);
    }
  }

  private drawStations(draw: CanvasRenderingContext2D, view: LabelView, covered: readonly Box[]) {
    const { width, height } = view.size;
    const hulls = this.craftHulls(view);
    for (const station of view.frame.stations) {
      const place = this.onScreen(view, station);
      if (!place) continue;
      const [x, y] = place.at;
      if (station.inContact && view.craft) {
        const middle = this.project(new THREE.Vector3(), view.camera, view.size);
        if (middle) {
          // From the edge of the spacecraft, so the line doesn't cross it.
          const length = Math.hypot(x - middle[0], y - middle[1]) || 1;
          const from = Math.min(0.9, (height * 0.17) / length);
          draw.strokeStyle = "rgba(56,224,140,.9)";
          draw.lineWidth = 1.5;
          draw.beginPath();
          draw.moveTo(middle[0] + (x - middle[0]) * from, middle[1] + (y - middle[1]) * from);
          draw.lineTo(x, y);
          draw.stroke();
        }
      }
      const outside = x < 8 || y < 8 || x > width - 8 || y > height - 8;
      if (outside || covered.some((box) => overlap(box, [x - 4, y - 4, x + 4, y + 4]))) continue;
      draw.fillStyle = "#38e08c";
      draw.beginPath();
      draw.arc(x, y, 3.5, 0, 2 * Math.PI);
      draw.fill();
      const name: Box = [x + 6, y - 7, x + 12 + station.name.length * 6.2, y + 7];
      const free =
        name[2] < width &&
        !covered.some((box) => overlap(box, name)) &&
        !hulls.some((hull) => touches(hull, name));
      if (free) this.write(draw, station.name, [x + 9, y], { align: "left", size: 10 });
    }
  }

  private write(
    draw: CanvasRenderingContext2D,
    text: string,
    at: Point,
    how: { align: CanvasTextAlign; size: number; mono?: boolean; colour?: string },
  ) {
    const face = how.mono
      ? '500 12px "JetBrains Mono", monospace'
      : `600 ${how.size}px Inter, sans-serif`;
    draw.font = face;
    draw.textAlign = how.align;
    draw.textBaseline = "middle";
    draw.lineWidth = 3;
    draw.strokeStyle = "rgba(2,6,16,.75)";
    draw.strokeText(text, ...at);
    draw.fillStyle = how.colour ?? "#e8f3ff";
    draw.fillText(text, ...at);
  }

  /** Arrows to the Sun and the Earth, where the arrays face, and the angle between them and the Sun. */
  private drawArrows(draw: CanvasRenderingContext2D, view: LabelView, covered: readonly Box[]) {
    const { craft, camera, size, sun, up, arrays, frame } = view;
    if (!craft || !arrays) return;
    const { radius } = craft.model;
    const arrow = (
      direction: THREE.Vector3,
      reach: readonly [number, number],
      { name, colour, dashed = false }: { name: string; colour: string; dashed?: boolean },
    ): boolean => {
      const along = (far: number) =>
        this.project(direction.clone().multiplyScalar(radius * far), camera, size);
      const from = along(reach[0]);
      // Shorter where its name would leave the picture, as towards a high Sun.
      const to = [1, 0.9, 0.8, 0.7]
        .map((share) => along(reach[1] * share))
        .find((tip) => tip !== null && inside(tip, size));
      if (!from || !to) return false;
      const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
      // Seen almost end on, an arrow says nothing.
      if (length < 14) return false;
      const [x, y] = [(to[0] - from[0]) / length, (to[1] - from[1]) / length];
      draw.strokeStyle = colour;
      draw.fillStyle = colour;
      draw.lineWidth = 1.5;
      draw.setLineDash(dashed ? [4, 4] : []);
      draw.beginPath();
      draw.moveTo(...from);
      draw.lineTo(...to);
      draw.stroke();
      draw.setLineDash([]);
      draw.beginPath();
      draw.moveTo(to[0] + x * 7, to[1] + y * 7);
      draw.lineTo(to[0] - y * 4, to[1] + x * 4);
      draw.lineTo(to[0] + y * 4, to[1] - x * 4);
      draw.fill();
      const align = x > 0.35 ? "left" : x < -0.35 ? "right" : "center";
      const at: Point = [to[0] + x * 16, to[1] + y * 16];
      const long = name.length * 6.6;
      const left = at[0] - { left: 0, center: long / 2, right: long }[align];
      const box: Box = [left, at[1] - 8, left + long, at[1] + 8];
      if (!covered.some((other) => overlap(other, box))) {
        this.write(draw, name, at, { align, size: 11 });
      }
      return true;
    };
    if (frame.moment) {
      arrow(up.clone().negate(), [0.75, 1.3], { name: "Earth", colour: ARROWS.earth });
    }
    const { sunAngleDeg } = frame.picture;
    if (!sun || sunAngleDeg === null) return;
    // From the Sun its own arrow is end on, and an angle to it has nowhere to start.
    if (!arrow(sun, [0.75, 1.5], { name: "Sun", colour: ARROWS.sun })) return;
    if (sunAngleDeg <= 4 || sunAngleDeg >= 176) return;
    arrow(arrays, [0.35, 1.3], { name: "Arrays", colour: ARROWS.arrays, dashed: true });
    const angle = arrays.angleTo(sun);
    const steps = 24;
    const arc = Array.from({ length: steps + 1 }, (_, index) => {
      const share = index / steps;
      const direction = arrays
        .clone()
        .multiplyScalar(Math.sin((1 - share) * angle))
        .addScaledVector(sun, Math.sin(share * angle))
        .normalize();
      return this.project(direction.multiplyScalar(radius * 0.95), camera, size);
    });
    if (arc.some((point) => point === null)) return;
    draw.strokeStyle = "rgba(255,246,224,.6)";
    draw.lineWidth = 1.5;
    draw.beginPath();
    for (const point of arc) if (point) draw.lineTo(...point);
    draw.stroke();
    const middle = arc[steps / 2];
    if (middle) {
      this.write(draw, `${sunAngleDeg.toFixed(0)}°`, [middle[0], middle[1] - 12], {
        align: "center",
        size: 12,
        mono: true,
        colour: "#fff6e0",
      });
    }
  }
}
