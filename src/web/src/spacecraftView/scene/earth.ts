import * as THREE from "three";

import { POLAR_SHARE } from "../wgs84";
import { type EarthMap, type Ring, unwrapRing } from "./earthMap";

const RADIANS = Math.PI / 180;
const MASK = { width: 4096, height: 2048 };

/**
 * Where a place is on an Earth that hasn't turned, X toward Greenwich, in equatorial radii. It is
 * the WGS84 ellipsoid: on a sphere the ground below a spacecraft would be up to 21 km off.
 */
export function groundPoint(latitudeDeg: number, longitudeDeg: number, radius = 1): THREE.Vector3 {
  const [latitude, longitude] = [latitudeDeg * RADIANS, longitudeDeg * RADIANS];
  const squeezed = POLAR_SHARE ** 2;
  // From the axis to the surface, along the line a latitude is measured by.
  const across = 1 / Math.sqrt(1 - (1 - squeezed) * Math.sin(latitude) ** 2);
  return new THREE.Vector3(
    across * Math.cos(latitude) * Math.cos(longitude),
    across * Math.cos(latitude) * Math.sin(longitude),
    across * squeezed * Math.sin(latitude),
  ).multiplyScalar(radius);
}

/** The land as a one-channel picture, longitude across and latitude down, for the Earth's shader. */
function landMask({ countries }: EarthMap): THREE.DataTexture {
  const canvas = document.createElement("canvas");
  Object.assign(canvas, MASK);
  const draw = canvas.getContext("2d", { willReadFrequently: true });
  if (!draw) throw new Error("This browser has no 2D canvas");
  const trace = (ring: Ring, shift: number) => {
    ring.forEach(([longitude, latitude], index) => {
      const x = ((longitude + shift + 180) / 360) * MASK.width;
      const y = ((90 - latitude) / 180) * MASK.height;
      if (index === 0) draw.moveTo(x, y);
      else draw.lineTo(x, y);
    });
    draw.closePath();
  };
  for (const { land } of countries) {
    for (const piece of land) {
      const rings = piece.map(unwrapRing);
      for (const shift of [-360, 0, 360]) {
        draw.beginPath();
        for (const ring of rings) trace(ring, shift);
        draw.fill("evenodd");
      }
    }
  }
  const painted = draw.getImageData(0, 0, MASK.width, MASK.height).data;
  const land = Uint8Array.from({ length: MASK.width * MASK.height }, (_, i) => painted[i * 4 + 3]);
  const texture = new THREE.DataTexture(land, MASK.width, MASK.height, THREE.RedFormat);
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.wrapS = THREE.RepeatWrapping;
  texture.anisotropy = 8;
  texture.unpackAlignment = 1;
  texture.needsUpdate = true;
  return texture;
}

/** The map's coasts, or the borders between countries, as lines just above the ground. */
function mapLines({ arcs, uses }: EarthMap, which: "coasts" | "borders"): THREE.BufferGeometry {
  const points: number[] = [];
  arcs.forEach((arc, index) => {
    // An arc two countries share is a border.
    if (uses[index] > 1 !== (which === "borders")) return;
    for (let step = 1; step < arc.length; step++) {
      const [from, to] = [arc[step - 1], arc[step]];
      if (Math.abs(to[0] - from[0]) >= 180) continue;
      // A hair above the ground, so the sphere never hides its own lines.
      points.push(...groundPoint(from[1], from[0], 1.0004).toArray());
      points.push(...groundPoint(to[1], to[0], 1.0004).toArray());
    }
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  return geometry;
}

const POLAR = `const float POLAR = ${POLAR_SHARE.toFixed(8)};`;

// A sphere of radius 1, squeezed along its axis by the mesh's own scale.
const GROUND_VERTEX = `
${POLAR}
varying vec3 outward; varying vec3 place; varying vec3 spot;
void main() {
  place = position;
  spot = (modelMatrix * vec4(position, 1.)).xyz;
  outward = normalize(mat3(modelMatrix) * (position / vec3(1., 1., POLAR * POLAR)));
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`;

const GROUND_FRAGMENT = `
${POLAR}
uniform sampler2D land; uniform vec3 sun; uniform vec3 eye;
varying vec3 outward; varying vec3 place; varying vec3 spot;
float grid(float x) {
  float width = min(fwidth(x), .2);
  float away = abs(fract(x - .5) - .5);
  return 1. - smoothstep(width * .4, width * 1.5, away);
}
void main() {
  vec3 n = normalize(outward), l = normalize(place), e = normalize(eye - spot);
  float lon = atan(l.y, l.x), lat = atan(l.z, length(l.xy) * POLAR);
  // The longitude jumps at the date line; the smaller of two derivatives is the true one.
  float u = lon / 6.2831853 + .5, u2 = fract(u + .5) - .5, v = .5 - lat / 3.14159265;
  vec2 dx = vec2(abs(dFdx(u)) < abs(dFdx(u2)) ? dFdx(u) : dFdx(u2), dFdx(v));
  vec2 dy = vec2(abs(dFdy(u)) < abs(dFdy(u2)) ? dFdy(u) : dFdy(u2), dFdy(v));
  float ground = textureGrad(land, vec2(u, v), dx, dy).r;
  float soft = clamp(fwidth(ground) * .7, .03, .5);
  ground = smoothstep(.5 - soft, .5 + soft, ground);
  float lit = dot(n, sun), day = smoothstep(-.10, .22, lit);
  vec3 sea = mix(vec3(.040, .17, .42), vec3(.13, .42, .76), day * (.2 + .8 * max(lit, 0.)));
  vec3 colour = mix(sea, vec3(.030, .105, .255) * (.75 + .5 * max(lit, 0.)), ground * .9);
  float lines = max(grid(lon / .17453293) * step(abs(lat), 1.4), grid(lat / .17453293));
  colour += vec3(.70, .88, 1.) * lines * .07;
  vec3 halfway = normalize(sun + e);
  colour += vec3(.75, .9, 1.) * pow(max(dot(n, halfway), 0.), 60.) * .35 * day * (1. - ground);
  vec3 night = mix(vec3(.010, .028, .085), vec3(.016, .045, .120), ground);
  colour = mix(night + vec3(.70, .88, 1.) * lines * .018, colour, day);
  colour += vec3(.42, .72, 1.) * pow(1. - clamp(dot(n, e), 0., 1.), 5.) * (.06 + .62 * day);
  gl_FragColor = vec4(colour, 1.);
}`;

const AIR_VERTEX = `
varying vec3 place;
void main() {
  place = (modelMatrix * vec4(position, 1.)).xyz;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
}`;

const AIR_FRAGMENT = `
${POLAR}
uniform vec3 sun; uniform vec3 eye;
varying vec3 place;
void main() {
  // The rim's glow by how close the line of sight passes over the ground, in a space stretched
  // along the axis, where the ground is a sphere of radius 1.
  vec3 round = vec3(1., 1., 1. / POLAR), from = eye * round;
  vec3 along = normalize(place * round - from);
  vec3 nearest = from - along * dot(from, along);
  float height = max(length(nearest) - 1., 0.);
  float day = smoothstep(-.25, .2, dot(normalize(nearest), sun));
  float air = exp(-height / .0055) * .85 + exp(-height / .018) * .22;
  vec3 colour = mix(vec3(.18, .42, .95), vec3(.62, .86, 1.), exp(-height / .004));
  gl_FragColor = vec4(colour * air * (.05 + .95 * day), 1.);
}`;

/** The drawn Earth, in Earth radii: turned by `globe`, lit from `sun` and seen from `eye`. */
export type DrawnEarth = {
  root: THREE.Group;
  globe: THREE.Group;
  sun: THREE.Vector3;
  eye: THREE.Vector3;
};

/** Build the Earth from its map, once: its land, its lines and its air. */
export function drawEarth(map: EarthMap): DrawnEarth {
  const sun = new THREE.Vector3(1, 0, 0);
  const eye = new THREE.Vector3(0, 0, 1.1);
  const uniforms = { land: { value: landMask(map) }, sun: { value: sun }, eye: { value: eye } };
  const globe = new THREE.Group();
  const ground = new THREE.Mesh(
    new THREE.SphereGeometry(1, 256, 128).rotateX(Math.PI / 2),
    new THREE.ShaderMaterial({
      uniforms,
      vertexShader: GROUND_VERTEX,
      fragmentShader: GROUND_FRAGMENT,
    }),
  );
  ground.scale.z = POLAR_SHARE;
  globe.add(ground);
  for (const [which, opacity] of [
    ["coasts", 0.5],
    ["borders", 0.2],
  ] as const) {
    globe.add(
      new THREE.LineSegments(
        mapLines(map, which),
        new THREE.LineBasicMaterial({
          color: "#aadcff",
          transparent: true,
          opacity,
          toneMapped: false,
        }),
      ),
    );
  }
  const root = new THREE.Group();
  root.add(
    globe,
    new THREE.Mesh(
      new THREE.SphereGeometry(1.07, 128, 64),
      new THREE.ShaderMaterial({
        uniforms,
        vertexShader: AIR_VERTEX,
        fragmentShader: AIR_FRAGMENT,
        side: THREE.BackSide,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      }),
    ),
  );
  return { root, globe, sun, eye };
}

/** Fixed stars all round, the same ones every time. */
export function drawStars(): THREE.Group {
  const group = new THREE.Group();
  let seed = 11;
  const random = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  for (const [count, size, shade] of [
    [1500, 1, 0.36],
    [420, 1.5, 0.62],
    [70, 2.3, 0.95],
  ]) {
    const points: number[] = [];
    for (let index = 0; index < count; index++) {
      const z = random() * 2 - 1;
      const angle = random() * 2 * Math.PI;
      const across = 4 * Math.sqrt(1 - z * z);
      points.push(across * Math.cos(angle), across * Math.sin(angle), 4 * z);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
    const color = new THREE.Color(shade * 0.86, shade * 0.93, shade);
    group.add(
      new THREE.Points(
        geometry,
        new THREE.PointsMaterial({ size, sizeAttenuation: false, color, toneMapped: false }),
      ),
    );
  }
  return group;
}

/** The Sun: a white disc in a soft glow. */
export function drawSun(): THREE.Sprite {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 256;
  const draw = canvas.getContext("2d");
  if (!draw) throw new Error("This browser has no 2D canvas");
  const glow = draw.createRadialGradient(128, 128, 0, 128, 128, 128);
  glow.addColorStop(0, "#fff");
  glow.addColorStop(0.045, "#fff");
  glow.addColorStop(0.07, "rgba(255,248,232,.55)");
  glow.addColorStop(0.25, "rgba(200,225,255,.13)");
  glow.addColorStop(1, "rgba(150,200,255,0)");
  draw.fillStyle = glow;
  draw.fillRect(0, 0, 256, 256);
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({
      map: new THREE.CanvasTexture(canvas),
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      toneMapped: false,
    }),
  );
  sprite.scale.setScalar(1.5);
  return sprite;
}
