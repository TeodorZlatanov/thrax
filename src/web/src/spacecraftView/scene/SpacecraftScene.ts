import * as THREE from "three";

import { CAMERA_HEIGHT_DEG, type CameraName } from "../cameras";
import type { SpacecraftPicture } from "../decidePicture";
import { groundSeen } from "../imagerView";
import type { Moment, Place, SpacecraftShape } from "../pictureApi";
import { ARRAYS_AXIS, between, type Quaternion, toInertial, turnDeg, type Vec3 } from "../rotation";
import { EARTH_RADIUS_KM } from "../wgs84";
import type { NamedCountry } from "./countries";
import { type DrawnEarth, drawEarth, drawStars, drawSun, groundPoint } from "./earth";
import type { EarthMap } from "./earthMap";
import { GroundPictures, type GroundState } from "./groundPictures";
import { Labels } from "./labels";
import { buildSpacecraft, release, type SpacecraftModel3d } from "./spacecraftModel";

const RADIANS = Math.PI / 180;
const S_BAND_HALF_BEAM_DEG = 35;
/** A new packet's attitude is reached in this long, before the next one comes. */
const EASE_MS = 900;
/** A faster screen gains nothing from more than 60 frames a second. */
const FRAME_MS = 1000 / 60;
/** A screen's own frames come a little early or late; one this near its time is on time. */
const EARLY_MS = 2;
const RESTORED_WITHIN_MS = 5000;

/** A ground station as the view draws it. */
export type StationInView = {
  name: string;
  latitudeDeg: number;
  longitudeDeg: number;
  inContact: boolean;
};

/** Everything one frame is drawn from. */
export type SceneFrame = {
  picture: SpacecraftPicture;
  /** Null without an orbit: then there is no Earth. */
  moment: Moment | null;
  sunDirection: Vec3 | null;
  stations: readonly StationInView[];
  /** The country below, whose name stands out. */
  below: string | null;
  /** Half the imager's swath as a share of the picture's height; null without an imager. */
  halfSwathShare: number | null;
};

type Local = { up: THREE.Vector3; along: THREE.Vector3; across: THREE.Vector3 };

/** How the scene behaves, and whom it tells. */
export type SceneOptions = {
  /** Reduced motion: nothing eases or fades. */
  still: boolean;
  /** The graphics card went and didn't come back in time, or is back after all. */
  onStopped: () => void;
  onResumed: () => void;
  /** How the ground stands under the imager, each time that changes. */
  onGround: (state: GroundState) => void;
};

/** `lift` is how far above the middle the spacecraft stands, as a share of the height. */
export type LargeView = { camera: CameraName; lift: number };
/** The scene from another camera, on a canvas elsewhere on the screen. */
export type SmallView = { camera: CameraName; element: HTMLCanvasElement };
/** One picture and its size, in CSS pixels. */
type View = LargeView & { width: number; height: number };

const NORTH = new THREE.Vector3(0, 0, 1);
/** Up through the imager is the body's +X, the way it scans; it looks down the body's -Z. */
const IMAGER_UPRIGHT = new THREE.Quaternion().setFromAxisAngle(NORTH, -Math.PI / 2);
/**
 * Where on the screen the ground is looked for, to know which pictures cover it. Looking down, these
 * find every tile. Towards the horizon tiles are small, and the few they miss keep the coarse one.
 */
const ACROSS_THE_SCREEN = Array.from({ length: 33 * 21 }, (_, index) => {
  return new THREE.Vector2((index % 33) / 16 - 1, Math.floor(index / 33) / 10 - 1);
});

const vector = (components: Vec3) => new THREE.Vector3(...components);
/** three.js keeps the scalar last. */
const turned = ([w, x, y, z]: Quaternion) => new THREE.Quaternion(x, y, z, w);

function cone(halfAngleDeg: number, length: number, colour: string, opacity: number): THREE.Mesh {
  const radius = Math.tan(halfAngleDeg * RADIANS) * length;
  // Its point at the origin, opening along -Y, and fading out along its length.
  const geometry = new THREE.ConeGeometry(radius, length, 64, 1, true).translate(0, -length / 2, 0);
  const { position } = geometry.attributes;
  const fade = Array.from({ length: position.count }, (_, index) => {
    const left = 1 + position.getY(index) / length;
    return [left, left, left];
  }).flat();
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(fade, 3));
  return new THREE.Mesh(
    geometry,
    new THREE.MeshBasicMaterial({
      color: colour,
      vertexColors: true,
      transparent: true,
      opacity,
      side: THREE.DoubleSide,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      toneMapped: false,
    }),
  );
}

/**
 * The spacecraft over the Earth, drawn in TEME. Two scenes share one eye: the Earth in Earth radii
 * behind, and the spacecraft in metres in front. It decides nothing of what is shown.
 */
export class SpacecraftScene {
  private readonly canvas: HTMLCanvasElement;
  private readonly frame: () => SceneFrame | null;
  private readonly options: SceneOptions;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly far = new THREE.Scene();
  private readonly near = new THREE.Scene();
  private readonly earth: DrawnEarth;
  private readonly stars = drawStars();
  private readonly sun = drawSun();
  private readonly sunlight = new THREE.DirectionalLight("#fff6e8", 4);
  private readonly earthlight = new THREE.DirectionalLight("#79b4ff", 0.6);
  private readonly fill = new THREE.DirectionalLight("#9cc6ff", 0.15);
  private readonly ambient = new THREE.AmbientLight("#8fb8ff", 0.05);
  private readonly beam = cone(S_BAND_HALF_BEAM_DEG, 1.1, "#6cc4ff", 0.13);
  private readonly sight = cone(0.8, 4, "#8fd2ff", 0.3);
  private readonly camera = new THREE.PerspectiveCamera(CAMERA_HEIGHT_DEG, 1, 0.05, 40);
  private readonly farCamera = new THREE.PerspectiveCamera(CAMERA_HEIGHT_DEG, 1, 0.01, 9);
  private readonly pictures: GroundPictures;
  private groundState: GroundState = "loading";
  /** The place the imager looks at; null past the Earth. */
  private middle: Place | null = null;
  private readonly labels: Labels;
  private craft: SpacecraftModel3d | null = null;
  private large: LargeView = { camera: "around", lift: 0 };
  private small: SmallView | null = null;
  private azimuthDeg: number | null = null;
  private elevationDeg = 17;
  private zoom = 1;
  private ease: { from: Quaternion; to: Quaternion; atMs: number } | null = null;
  private handle = 0;
  private nextFrameMs = 0;
  private lostTimer: ReturnType<typeof setTimeout> | undefined;
  private running = false;

  /**
   * Draw on `canvas`, with the words of the scene on `overlay` above it. Throws when the browser
   * has no WebGL 2.
   */
  constructor(
    canvas: HTMLCanvasElement,
    overlay: HTMLCanvasElement,
    earth: { map: EarthMap; countries: readonly NamedCountry[] },
    frame: () => SceneFrame | null,
    options: SceneOptions,
  ) {
    this.canvas = canvas;
    this.frame = frame;
    this.options = options;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.autoClear = false;
    this.renderer.setClearColor("#02050d");
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    // Once a frame, however many pictures it draws.
    this.renderer.shadowMap.autoUpdate = false;
    this.labels = new Labels(overlay, earth.countries, options.still);
    this.earth = drawEarth(earth.map);
    this.pictures = new GroundPictures(this.earth.sun, options.still);
    this.earth.globe.add(this.pictures.group);
    this.far.add(this.earth.root, this.stars, this.sun);

    const { shadow } = this.sunlight;
    this.sunlight.castShadow = true;
    shadow.mapSize.set(2048, 2048);
    shadow.bias = -0.0004;
    shadow.normalBias = 0.002;
    Object.assign(shadow.camera, {
      left: -0.8,
      right: 0.8,
      top: 0.8,
      bottom: -0.8,
      near: 0.5,
      far: 5,
    });
    this.near.add(this.sunlight, this.sunlight.target, this.earthlight, this.fill, this.ambient);
    this.near.add(this.beam, this.sight);
    this.reflect();
    canvas.addEventListener("webglcontextlost", this.lost);
    canvas.addEventListener("webglcontextrestored", this.restored);
  }

  /** Draw a spacecraft of this shape in place of the last, and free what that one held. */
  show(shape: SpacecraftShape) {
    this.dropCraft();
    this.craft = buildSpacecraft(shape);
    this.near.add(this.craft.solid, this.craft.hologram, this.craft.outline);
    this.ease = null;
  }

  /** Choose what the whole canvas shows, and a small one beside it, or null for none. */
  look(large: LargeView, small: SmallView | null) {
    this.large = large;
    this.small = small;
  }

  start() {
    if (this.running) return;
    this.running = true;
    this.handle = requestAnimationFrame(this.tick);
  }

  stop() {
    this.running = false;
    cancelAnimationFrame(this.handle);
  }

  /** Go round the spacecraft; the camera never goes over the top. */
  turnCamera(azimuthDeg: number, elevationDeg: number) {
    this.azimuthDeg = (this.azimuthDeg ?? 0) + azimuthDeg;
    this.elevationDeg = Math.min(85, Math.max(-60, this.elevationDeg + elevationDeg));
  }

  /** Nearer below 1, farther above it. */
  zoomBy(factor: number) {
    this.zoom = Math.min(2.6, Math.max(0.45, this.zoom * factor));
  }

  resetCamera() {
    this.azimuthDeg = null;
    this.elevationDeg = 17;
    this.zoom = 1;
  }

  dispose() {
    this.stop();
    clearTimeout(this.lostTimer);
    this.canvas.removeEventListener("webglcontextlost", this.lost);
    this.canvas.removeEventListener("webglcontextrestored", this.restored);
    this.dropCraft();
    this.near.environment?.dispose();
    this.pictures.release();
    release(this.far);
    release(this.near);
    this.sunlight.dispose();
    this.renderer.dispose();
  }

  private readonly lost = (event: Event) => {
    // Without this the browser never gives the context back.
    event.preventDefault();
    this.lostTimer = setTimeout(this.options.onStopped, RESTORED_WITHIN_MS);
  };

  private readonly restored = () => {
    clearTimeout(this.lostTimer);
    this.near.environment?.dispose();
    this.reflect();
    this.options.onResumed();
  };

  private readonly tick = (nowMs: number) => {
    if (!this.running) return;
    this.handle = requestAnimationFrame(this.tick);
    if (nowMs < this.nextFrameMs - EARLY_MS || this.renderer.getContext().isContextLost()) return;
    // From when it was due, not from when it came, so a 144 Hz screen gets 60 and not 48.
    this.nextFrameMs = Math.max(this.nextFrameMs + FRAME_MS, nowMs);
    const frame = this.frame();
    if (frame) this.draw(frame, nowMs);
  };

  private dropCraft() {
    if (!this.craft) return;
    for (const root of [this.craft.solid, this.craft.hologram, this.craft.outline]) {
      this.near.remove(root);
      release(root);
    }
    this.craft = null;
  }

  /** What the shiny parts reflect: black sky above, and the Earth's blue below. */
  private reflect() {
    const scene = new THREE.Scene();
    const material = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      vertexShader: `varying vec3 place;
        void main() { place = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }`,
      fragmentShader: `varying vec3 place;
        void main() {
          float height = normalize(place).y, earth = smoothstep(-.34, -.42, height);
          float limb = exp(-pow((height + .37) / .05, 2.));
          gl_FragColor = vec4(mix(vec3(.004, .006, .012), vec3(.10, .30, .66), earth) + vec3(.35, .6, .95) * limb, 1.);
        }`,
    });
    const sky = new THREE.Mesh(new THREE.SphereGeometry(5, 48, 32), material);
    scene.add(sky);
    const generator = new THREE.PMREMGenerator(this.renderer);
    this.near.environment = generator.fromScene(scene, 0, 0.1, 20).texture;
    generator.dispose();
    release(sky);
  }

  /** The attitude to draw now: a measured one is eased onto, never beyond, and never guessed. */
  private attitudeNow({ spacecraft }: SpacecraftPicture, nowMs: number): Quaternion | null {
    if (spacecraft.kind === "none") return null;
    const { attitude, kind } = spacecraft;
    if (kind !== "measured" || this.options.still) {
      this.ease = null;
      return attitude;
    }
    if (this.ease === null) this.ease = { from: attitude, to: attitude, atMs: nowMs };
    const share = Math.min(1, (nowMs - this.ease.atMs) / EASE_MS);
    const now = between(this.ease.from, this.ease.to, share);
    if (turnDeg(this.ease.to, attitude) > 1e-4)
      this.ease = { from: now, to: attitude, atMs: nowMs };
    return now;
  }

  /** Up, along the track and across it, or a fixed frame without an orbit. */
  private localFrame(moment: Moment | null): Local {
    if (!moment) {
      return {
        up: new THREE.Vector3(0, 0, 1),
        along: new THREE.Vector3(1, 0, 0),
        across: new THREE.Vector3(0, 1, 0),
      };
    }
    const up = vector(moment.positionKm).normalize();
    const across = up.clone().cross(vector(moment.velocityKmPerS)).normalize();
    return { up, across, along: across.clone().cross(up).normalize() };
  }

  /** Point both cameras at the spacecraft, from round it or from where the sunlight comes. */
  private placeCamera(local: Local, sun: THREE.Vector3 | null, view: View) {
    const { width, height, lift } = view;
    const aspect = width / height;
    const narrow = aspect < 1.25 ? 1.25 / aspect : 1;
    const distance = (this.craft?.radius ?? 0.4) * narrow;
    if (view.camera === "from-the-sun" && sun) {
      this.camera.up.copy(NORTH);
      this.camera.position.copy(sun).multiplyScalar(distance * 5);
    } else {
      this.camera.up.copy(local.up);
      this.camera.position
        .copy(this.aroundFrom(local, sun))
        .multiplyScalar(distance * 5.6 * this.zoom);
    }
    this.camera.lookAt(0, 0, 0);
    this.farCamera.quaternion.copy(this.camera.quaternion);
    this.farCamera.position.copy(this.earth.eye);
    for (const camera of [this.camera, this.farCamera]) {
      camera.aspect = aspect;
      camera.setViewOffset(width, height, 0, height * lift, width, height);
      camera.updateProjectionMatrix();
      camera.updateMatrixWorld();
    }
  }

  /** The direction to Around's eye. */
  private aroundFrom(local: Local, sun: THREE.Vector3 | null): THREE.Vector3 {
    // Start where the Sun lights the side we see, about an eighth of a turn from it.
    this.azimuthDeg ??=
      sun === null ? 38 : Math.atan2(sun.dot(local.across), sun.dot(local.along)) / RADIANS - 48;
    const [azimuth, elevation] = [this.azimuthDeg * RADIANS, this.elevationDeg * RADIANS];
    return local.up
      .clone()
      .multiplyScalar(Math.sin(elevation))
      .addScaledVector(local.along, Math.cos(elevation) * Math.cos(azimuth))
      .addScaledVector(local.across, Math.cos(elevation) * Math.sin(azimuth));
  }

  /** The ground as the imager looks at it, with real pictures of it where there are any. */
  private renderThroughImager(
    moment: Moment,
    attitude: Quaternion,
    { width, height }: { width: number; height: number },
    nowMs: number,
  ) {
    const camera = this.farCamera;
    camera.quaternion.copy(turned(attitude)).multiply(IMAGER_UPRIGHT);
    camera.position.copy(this.earth.eye);
    camera.aspect = width / height;
    camera.clearViewOffset();
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    const groundAt = (screen: THREE.Vector2) => {
      const look = new THREE.Vector3(screen.x, screen.y, 0.5).unproject(camera);
      const { x, y, z } = look.sub(camera.position).normalize();
      return groundSeen(moment, [x, y, z]);
    };
    this.middle = groundAt(new THREE.Vector2());
    const inView = () => {
      const places = ACROSS_THE_SCREEN.map(groundAt).filter((place) => place !== null);
      return { places, middle: this.middle ?? places[0] ?? null };
    };
    const state = this.pictures.look(inView, nowMs);
    if (state !== this.groundState) {
      this.groundState = state;
      this.options.onGround(state);
    }
    this.renderer.setViewport(0, 0, width, height);
    this.renderer.clear();
    this.pictures.group.visible = true;
    this.renderer.render(this.far, camera);
    this.pictures.group.visible = false;
  }

  private render(local: Local, sun: THREE.Vector3 | null, inEclipse: boolean, view: View) {
    this.placeCamera(local, sun, view);
    this.light(local, sun, inEclipse);
    this.renderer.setViewport(0, 0, view.width, view.height);
    this.renderer.clear();
    this.renderer.render(this.far, this.farCamera);
    this.renderer.clearDepth();
    this.renderer.render(this.near, this.camera);
  }

  /** The small picture first, in the corner of the same buffer; the large one then covers it. */
  private renderSmall(local: Local, sun: THREE.Vector3 | null, inEclipse: boolean, scale: number) {
    if (!this.small) return;
    const { element, camera } = this.small;
    const [width, height] = [element.clientWidth, element.clientHeight];
    const draw = element.getContext("2d");
    if (!draw || width === 0 || height === 0) return;
    this.render(local, sun, inEclipse, { camera, width, height, lift: 0 });
    const [pixelsWide, pixelsHigh] = [Math.floor(width * scale), Math.floor(height * scale)];
    if (element.width !== pixelsWide || element.height !== pixelsHigh) {
      element.width = pixelsWide;
      element.height = pixelsHigh;
    }
    const top = this.canvas.height - pixelsHigh;
    draw.drawImage(this.canvas, 0, top, pixelsWide, pixelsHigh, 0, 0, pixelsWide, pixelsHigh);
  }

  private draw(frame: SceneFrame, nowMs: number) {
    const [width, height] = [this.canvas.clientWidth, this.canvas.clientHeight];
    if (!this.craft || width === 0 || height === 0) return;
    const scale = Math.min(devicePixelRatio, 2, Math.sqrt(5e6 / (width * height)));
    if (this.renderer.getPixelRatio() !== scale) this.renderer.setPixelRatio(scale);
    const size = this.renderer.getSize(new THREE.Vector2());
    if (size.x !== width || size.y !== height) this.renderer.setSize(width, height, false);

    const { picture, moment } = frame;
    const local = this.localFrame(moment);
    const direction = moment?.sunDirection ?? frame.sunDirection;
    const sun = direction && vector(direction).normalize();
    const attitude = this.attitudeNow(picture, nowMs);
    this.poseCraft(picture, attitude);

    this.earth.root.visible = moment !== null;
    if (moment) {
      this.earth.eye.copy(vector(moment.positionKm)).divideScalar(EARTH_RADIUS_KM);
      this.earth.globe.rotation.z = moment.earthRotationDeg * RADIANS;
    }
    if (sun) this.earth.sun.copy(sun);
    const { eye } = this.earth;
    this.stars.position.copy(eye);
    this.sun.visible = sun !== null;
    if (sun) this.sun.position.copy(sun).multiplyScalar(4).add(eye);

    this.renderer.shadowMap.needsUpdate = true;
    this.renderSmall(local, sun, picture.inEclipse, scale);
    const throughImager = this.large.camera === "imager";
    if (!throughImager) {
      this.render(local, sun, picture.inEclipse, { ...this.large, width, height });
    } else if (moment && attitude && picture.spacecraft.kind !== "unknown") {
      this.renderThroughImager(moment, attitude, { width, height }, nowMs);
    } else {
      // Where it looks isn't known, so no ground is shown as if it were.
      this.renderer.setViewport(0, 0, width, height);
      this.renderer.clear();
      this.labels.clear();
      return;
    }
    this.labels.draw({
      frame,
      sun,
      up: local.up,
      arrays: attitude && vector(toInertial(attitude, ARRAYS_AXIS)),
      onGround: (latitudeDeg, longitudeDeg, radius) =>
        groundPoint(latitudeDeg, longitudeDeg, radius).applyEuler(this.earth.globe.rotation),
      craft:
        attitude && !throughImager ? { model: this.craft, quaternion: turned(attitude) } : null,
      swath:
        throughImager && frame.halfSwathShare !== null
          ? {
              half: frame.halfSwathShare * height,
              capturing: picture.capturing,
              middle: this.middle,
            }
          : null,
      camera: this.camera,
      farCamera: this.farCamera,
      size: { width, height, scale },
      nowMs,
    });
  }

  private light({ up }: Local, sun: THREE.Vector3 | null, inEclipse: boolean) {
    const day = sun ? Math.max(0, up.dot(sun)) : 0;
    if (sun) this.sunlight.position.copy(sun).multiplyScalar(2.5);
    this.sunlight.intensity = inEclipse || !sun ? 0 : 3.7;
    this.earthlight.position.copy(up).negate();
    this.earthlight.intensity = 0.15 + 1.6 * day;
    this.ambient.intensity = inEclipse ? 0.35 : 0.05;
    // A little light from behind the eye, so the near side is never lost in shadow.
    this.fill.position.copy(this.camera.position).addScaledVector(up, 0.6);
    this.fill.intensity = inEclipse ? 0.88 : 0.38;
    this.near.environmentRotation.setFromQuaternion(
      new THREE.Quaternion().setFromUnitVectors(up, new THREE.Vector3(0, 1, 0)).invert(),
    );
    this.near.environmentIntensity = 0.07 + 0.9 * day;
  }

  private poseCraft(picture: SpacecraftPicture, attitude: Quaternion | null) {
    if (!this.craft) return;
    const { solid, hologram, outline, front } = this.craft;
    const measured = picture.spacecraft.kind === "measured";
    solid.visible = attitude !== null && measured;
    hologram.visible = attitude !== null && !measured;
    outline.visible = attitude !== null && picture.dashed !== null;
    if (picture.dashed) outline.quaternion.copy(turned(picture.dashed.attitude));
    this.beam.visible = attitude !== null && picture.sbandOn;
    this.sight.visible =
      attitude !== null &&
      (picture.capturing || picture.mode === "NADIR" || picture.mode === "TARGET");
    if (attitude === null) return;
    const quaternion = turned(attitude);
    for (const root of [solid, hologram]) root.quaternion.copy(quaternion);
    // Both cones open along their own -Y, and the imager looks along the body's -Z.
    const look = new THREE.Quaternion().setFromUnitVectors(
      new THREE.Vector3(0, -1, 0),
      new THREE.Vector3(0, 0, -1).applyQuaternion(quaternion),
    );
    for (const mesh of [this.beam, this.sight]) {
      mesh.position.copy(front).applyQuaternion(quaternion);
      mesh.quaternion.copy(look);
    }
    (this.sight.material as THREE.MeshBasicMaterial).opacity = picture.capturing ? 0.9 : 0.3;
  }
}
