import * as THREE from "three";

import type { Place } from "../pictureApi";
import { groundPoint } from "./earth";
import { tileAt, tileDegrees, type TileId, tileKey, tilesFor } from "./groundTiles";
import { askThrax } from "../../session/askThrax";

/**
 * How the ground in the view stands: none in sight, a picture, one on its way, or none to be had,
 * from NASA or because `ops` itself isn't answering.
 */
export type GroundState = "none" | "shown" | "loading" | "no-nasa" | "no-ops";

/** The browser asks one address for six things at once, and the clock and the polls need theirs. */
const ASK_AT_ONCE = 3;
/** Longer than `ops` waits for NASA, so its own answer comes first. */
const TIMEOUT_MS = 15_000;
/** `ops` says when to ask again about NASA. When it is `ops` that is silent, soon. */
const ASK_OPS_AGAIN_AFTER_MS = 5000;
/** The tiles that cover the view change slowly, and finding them takes some hundreds of sums. */
const CHOOSE_EVERY_MS = 250;
const FADE_MS = 250;
/** A tile that leaves the screen is hidden, then forgotten, unless there are few. */
const HIDE_AFTER_MS = 1500;
const FORGET_AFTER_MS = 4000;
const KEEP_AT_MOST = 40;

const VERTEX = `
varying vec2 at; varying vec3 outward;
void main() {
  at = uv;
  outward = normalize(mat3(modelMatrix) * position);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`;

const FRAGMENT = `
uniform sampler2D picture; uniform vec3 sun; uniform float opacity;
varying vec2 at; varying vec3 outward;
void main() {
  // The dark forests lifted, the bright deserts spared.
  vec3 colour = pow(texture2D(picture, at).rgb, vec3(.78));
  colour = colour * 1.55 / (1. + .62 * colour);
  float lit = dot(normalize(outward), sun), day = smoothstep(-.12, .10, lit);
  colour *= mix(vec3(.12, .15, .24), vec3(.72 + .38 * max(lit, 0.)), day);
  gl_FragColor = vec4(colour, opacity);
}`;

type Tile = {
  id: TileId;
  seenAtMs: number;
  asking: boolean;
  /** Why it didn't come when it was last asked for; kept while it is asked for again. */
  missing: "no-nasa" | "no-ops" | null;
  /** When a failed one may be asked for again. */
  againAtMs: number;
  opacity: number;
  mesh: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial> | null;
};

/**
 * A tile's own piece of the ground, in half-degree steps: a coarse tile in fewer would sink below
 * the drawn sphere between its corners. A finer tile stands a little higher, over the coarser one.
 */
function pieceOfGround({ level, row, column }: TileId): THREE.BufferGeometry {
  const size = tileDegrees(level);
  const [north, west] = [90 - row * size, -180 + column * size];
  const steps = Math.max(8, Math.ceil(size / 0.5));
  const points: number[] = [];
  const places: number[] = [];
  const corners: number[] = [];
  for (let down = 0; down <= steps; down++) {
    for (let across = 0; across <= steps; across++) {
      const latitude = Math.max(-90, north - (down / steps) * size);
      const longitude = west + (across / steps) * size;
      points.push(...groundPoint(latitude, longitude, 1 + 0.00001 * level).toArray());
      places.push(across / steps, down / steps);
      if (down === steps || across === steps) continue;
      const corner = down * (steps + 1) + across;
      const below = corner + steps + 1;
      corners.push(corner, below, corner + 1, corner + 1, below, below + 1);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(places, 2));
  geometry.setIndex(corners);
  return geometry;
}

/** Real pictures of the ground, laid over the drawn Earth where the imager looks. */
export class GroundPictures {
  readonly group = new THREE.Group();
  private readonly sun: THREE.Vector3;
  private readonly still: boolean;
  private readonly tiles = new Map<string, Tile>();
  private asking = 0;
  private wanted: { keys: readonly string[]; middle: Place | null; atMs: number } | null = null;
  private lookedAtMs: number | null = null;
  private released = false;

  /** `sun` is the drawn Earth's own direction to it, which moves in place. */
  constructor(sun: THREE.Vector3, still: boolean) {
    this.sun = sun;
    this.still = still;
  }

  /**
   * Show and ask for the ground in the view, and tell how it stands. `inView` finds the places
   * all over the view and the one to speak for it, the middle one when that is on the ground.
   */
  look(
    inView: () => { places: readonly Place[]; middle: Place | null },
    nowMs: number,
  ): GroundState {
    if (!this.wanted || nowMs - this.wanted.atMs >= CHOOSE_EVERY_MS) {
      const { places, middle } = inView();
      const ids = tilesFor(places);
      for (const id of ids) {
        const key = tileKey(id);
        if (this.tiles.has(key)) continue;
        const tile: Tile = {
          id,
          seenAtMs: nowMs,
          asking: false,
          missing: null,
          againAtMs: 0,
          opacity: 0,
          mesh: null,
        };
        this.tiles.set(key, tile);
      }
      this.wanted = { keys: ids.map(tileKey), middle, atMs: nowMs };
    }
    for (const key of this.wanted.keys) {
      const tile = this.tiles.get(key);
      if (tile) tile.seenAtMs = nowMs;
    }
    this.askForMore(nowMs);
    this.fadeAndForget(nowMs);
    return this.wanted.middle ? this.stateAt(this.wanted.middle, nowMs) : "none";
  }

  release() {
    this.released = true;
    for (const [key, tile] of this.tiles) this.forget(key, tile);
  }

  private askForMore(nowMs: number) {
    for (const tile of this.tiles.values()) {
      if (this.asking >= ASK_AT_ONCE) return;
      const waits = tile.asking || tile.mesh !== null || nowMs < tile.againAtMs;
      if (!waits && tile.seenAtMs === nowMs) void this.ask(tile);
    }
  }

  private async ask(tile: Tile) {
    tile.asking = true;
    this.asking++;
    // From when the answer failed to come, which may be long after it was asked for.
    const fail = (missing: "no-nasa" | "no-ops", againInMs: number) => {
      tile.missing = missing;
      tile.againAtMs = performance.now() + againInMs;
    };
    try {
      const response = await askThrax(`/api/ops/ground-pictures/${tileKey(tile.id)}`, {
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      // Only `ops` itself says when to ask again; a proxy in front of a stopped `ops` doesn't.
      const nasaRestsS = Number(response.headers.get("Retry-After"));
      if (response.status === 503 && nasaRestsS > 0) {
        fail("no-nasa", nasaRestsS * 1000);
        return;
      }
      if (!response.ok) throw new Error(`ops answered ${response.status}`);
      const picture = await createImageBitmap(await response.blob());
      if (this.released || this.tiles.get(tileKey(tile.id)) !== tile) {
        picture.close();
        return;
      }
      this.lay(tile, picture);
    } catch {
      // The drawn map stays, and the view says why.
      fail("no-ops", ASK_OPS_AGAIN_AFTER_MS);
    } finally {
      tile.asking = false;
      this.asking--;
    }
  }

  private lay(tile: Tile, picture: ImageBitmap) {
    const texture = new THREE.Texture(picture);
    texture.flipY = false;
    texture.minFilter = THREE.LinearMipmapLinearFilter;
    texture.anisotropy = 8;
    texture.needsUpdate = true;
    texture.addEventListener("dispose", () => picture.close());
    const material = new THREE.ShaderMaterial({
      uniforms: {
        picture: { value: texture },
        sun: { value: this.sun },
        opacity: { value: 0 },
      },
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      transparent: true,
    });
    tile.mesh = new THREE.Mesh(pieceOfGround(tile.id), material);
    tile.mesh.renderOrder = tile.id.level;
    this.group.add(tile.mesh);
  }

  private fadeAndForget(nowMs: number) {
    const elapsed = Math.min(FADE_MS, nowMs - (this.lookedAtMs ?? nowMs));
    this.lookedAtMs = nowMs;
    for (const [key, tile] of this.tiles) {
      const unseenMs = nowMs - tile.seenAtMs;
      if (tile.mesh) {
        tile.opacity = this.still ? 1 : Math.min(1, tile.opacity + elapsed / FADE_MS);
        tile.mesh.material.uniforms.opacity.value = tile.opacity;
        tile.mesh.visible = unseenMs < HIDE_AFTER_MS;
      }
      if (this.tiles.size > KEEP_AT_MOST && unseenMs > FORGET_AFTER_MS) this.forget(key, tile);
    }
  }

  private forget(key: string, { mesh }: Tile) {
    this.tiles.delete(key);
    if (!mesh) return;
    this.group.remove(mesh);
    mesh.geometry.dispose();
    (mesh.material.uniforms.picture.value as THREE.Texture).dispose();
    mesh.material.dispose();
  }

  private stateAt(middle: Place, nowMs: number): GroundState {
    const over = [...this.tiles.values()].filter(
      ({ id, seenAtMs }) => seenAtMs === nowMs && tileKey(tileAt(middle, id.level)) === tileKey(id),
    );
    if (over.some(({ mesh }) => mesh !== null)) return "shown";
    return over.find(({ missing }) => missing !== null)?.missing ?? "loading";
  }
}
