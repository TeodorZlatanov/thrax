import * as THREE from "three";

import type { SpacecraftShape } from "../pictureApi";

// The panels are drawn in millimetres on canvases of this many pixels a metre.
const PIXELS_PER_METRE = 2600;
const CELL_MM = { across: 40, along: 80 };

const X = new THREE.Vector3(1, 0, 0);
const Y = new THREE.Vector3(0, 1, 0);
const Z = new THREE.Vector3(0, 0, 1);

/** A box of the spacecraft in its own axes, in metres, with any lines drawn on it. */
type Part = {
  size: [number, number, number];
  at: THREE.Vector3;
  lines?: [THREE.Vector3, THREE.Vector3][];
};

/** One spacecraft ready to draw three ways, each turned on its own. */
export type SpacecraftModel3d = {
  /** As measured: lit by the Sun, with its surface. */
  solid: THREE.Group;
  /** As expected: a hologram with no surface detail. */
  hologram: THREE.Group;
  /** As a Command asks: its dashed outline. */
  outline: THREE.LineSegments;
  parts: readonly Part[];
  /** From its middle to about the end of a wing, in metres. */
  radius: number;
  /** The middle of the imager's face. */
  front: THREE.Vector3;
};

type Canvas = { canvas: HTMLCanvasElement; draw: CanvasRenderingContext2D };

function canvasOf(width: number, height: number): Canvas {
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(width * PIXELS_PER_METRE);
  canvas.height = Math.round(height * PIXELS_PER_METRE);
  const draw = canvas.getContext("2d");
  if (!draw) throw new Error("This browser has no 2D canvas");
  draw.scale(PIXELS_PER_METRE / 1000, PIXELS_PER_METRE / 1000);
  return { canvas, draw };
}

/** The black metal of the frame, the edges and the imager's tube. */
function blackened(): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({ color: "#14161b", roughness: 0.55, metalness: 0.5 });
}

/** A drawing as a texture: of colours to be seen, or of amounts to be read, such as a shine. */
function textureOf(
  { canvas }: Canvas,
  holds: "colours" | "amounts" = "colours",
): THREE.CanvasTexture {
  const texture = new THREE.CanvasTexture(canvas);
  if (holds === "colours") texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** A solar cell's outline, two of its corners cut, with its gold interconnect. */
function drawCell(
  { colour, shine }: { colour: CanvasRenderingContext2D; shine: CanvasRenderingContext2D },
  at: { x: number; y: number; mirrored: boolean; turned: boolean },
) {
  const { across, along } = CELL_MM;
  for (const context of [colour, shine]) {
    context.save();
    context.translate(at.x, at.y);
    if (at.turned) {
      context.rotate(Math.PI / 2);
      context.translate(0, -along + 0.5);
    }
    if (at.mirrored) {
      context.translate(across, 0);
      context.scale(-1, 1);
    }
    context.beginPath();
    context.moveTo(11, 0);
    context.lineTo(across - 0.6, 0);
    context.lineTo(across - 0.6, along - 1);
    context.lineTo(11, along - 1);
    context.lineTo(0, along - 12);
    context.lineTo(0, 11);
    context.closePath();
    if (context === shine) {
      context.fillStyle = "rgb(255,105,0)";
      context.fill();
    } else {
      const face = context.createLinearGradient(0, 0, across, along);
      face.addColorStop(0, "#14163a");
      face.addColorStop(1, "#0a0b20");
      context.fillStyle = face;
      context.fill();
      context.strokeStyle = "#cdb98a";
      context.lineWidth = 0.9;
      context.beginPath();
      context.moveTo(6, 7);
      context.lineTo(15, 20);
      context.lineTo(9, 39);
      context.lineTo(15, 58);
      context.lineTo(6, 72);
      context.stroke();
    }
    context.restore();
  }
}

type CellLayout = {
  rows: number;
  /** Pairs of cells side by side; 0 lays one cell along the panel's width. */
  pairs: number;
  /** The share of the panel's length left bare at the top. */
  bare?: number;
};

/** A panel of cells: near-black under thin gold lines, on a light plate. */
function cellPanel(width: number, height: number, layout: CellLayout): THREE.Material {
  const [colour, shine] = [canvasOf(width, height), canvasOf(width, height)];
  const [w, h] = [width * 1000, height * 1000];
  colour.draw.fillStyle = "#b4bac9";
  colour.draw.fillRect(0, 0, w, h);
  shine.draw.fillStyle = "rgb(0,135,0)";
  shine.draw.fillRect(0, 0, w, h);
  const top = (layout.bare ?? 0) * h;
  const row = (h - top) / layout.rows;
  const cells = { colour: colour.draw, shine: shine.draw };
  for (let index = 0; index < layout.rows; index++) {
    const from = top + index * row;
    for (let pair = 0; pair < layout.pairs; pair++) {
      const x = (pair + 0.5) * (w / layout.pairs) - 41;
      const y = from + (row - CELL_MM.along) / 2;
      drawCell(cells, { x, y, mirrored: false, turned: false });
      drawCell(cells, { x: x + 42, y, mirrored: true, turned: false });
    }
    if (layout.pairs === 0) {
      const y = from + (row - CELL_MM.across) / 2;
      drawCell(cells, { x: (w - CELL_MM.along) / 2, y, mirrored: index % 2 === 1, turned: true });
    }
    if (index > 0) {
      colour.draw.fillStyle = "#8a3423";
      colour.draw.fillRect(6, from - 0.7, w - 12, 1.4);
    }
  }
  const mask = textureOf(shine, "amounts");
  return new THREE.MeshPhysicalMaterial({
    map: textureOf(colour),
    roughnessMap: mask,
    roughness: 1,
    metalness: 0,
    iridescenceMap: mask,
    iridescence: 0.02,
    iridescenceIOR: 1.9,
    specularIntensity: 0.3,
    envMapIntensity: 1.1,
  });
}

/** A white plate with its fasteners. */
function plate(width: number, height: number, extra?: (draw: CanvasRenderingContext2D) => void) {
  const surface = canvasOf(width, height);
  const { draw } = surface;
  const [w, h] = [width * 1000, height * 1000];
  draw.fillStyle = "#a9b0c0";
  draw.fillRect(0, 0, w, h);
  draw.strokeStyle = "rgba(40,48,66,.28)";
  draw.lineWidth = 0.6;
  draw.strokeRect(5, 5, w - 10, h - 10);
  draw.fillStyle = "#6b7282";
  const fastener = (x: number, y: number) => {
    draw.beginPath();
    draw.arc(x, y, 1.5, 0, 2 * Math.PI);
    draw.fill();
  };
  for (let index = 0; index <= 4; index++) {
    for (const y of [9, h - 9]) fastener(9 + (index * (w - 18)) / 4, y);
  }
  for (let index = 0; index <= 7; index++) {
    for (const x of [9, w - 9]) fastener(x, 9 + (index * (h - 18)) / 7);
  }
  extra?.(draw);
  return new THREE.MeshStandardMaterial({
    map: textureOf(surface),
    roughness: 0.5,
    metalness: 0.25,
  });
}

/** The S-band patch: a cream square with its gold feed, beside the imager. */
function patchMaterial(size: number): THREE.Material {
  const surface = canvasOf(size, size);
  const { draw } = surface;
  const side = size * 1000;
  draw.fillStyle = "#e9e2cd";
  draw.fillRect(0, 0, side, side);
  draw.strokeStyle = "#b8ae90";
  draw.strokeRect(1, 1, side - 2, side - 2);
  draw.fillStyle = "#c99a3a";
  draw.beginPath();
  draw.arc(side / 2, side / 2, side / 6, 0, 2 * Math.PI);
  draw.fill();
  return new THREE.MeshStandardMaterial({ map: textureOf(surface), roughness: 0.6 });
}

/** A thin sheet with its own front and back, its front facing +Z before it is laid. */
function sheet(width: number, height: number, front: THREE.Material, back: THREE.Material) {
  const edge = blackened();
  return new THREE.Mesh(new THREE.BoxGeometry(width, height, 0.0018), [
    edge,
    edge,
    edge,
    edge,
    front,
    back,
  ]);
}

/** Put a flat mesh with its x and y along two directions of the body. */
function lay(
  parent: THREE.Group,
  mesh: THREE.Mesh,
  { x, y, at }: { x: THREE.Vector3; y: THREE.Vector3; at: THREE.Vector3 },
) {
  mesh.quaternion.setFromRotationMatrix(
    new THREE.Matrix4().makeBasis(x, y, new THREE.Vector3().crossVectors(x, y)),
  );
  mesh.position.copy(at);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  parent.add(mesh);
}

/** The imager's opening: a dark tube with its mirror and the small mirror in front of it. */
function imagerOpening(radius: number): THREE.Group {
  const group = new THREE.Group();
  const dark = blackened();
  const tube = new THREE.Mesh(
    new THREE.CylinderGeometry(radius, radius, 0.1, 64, 1, true),
    new THREE.MeshStandardMaterial({ color: "#08090c", roughness: 0.75, side: THREE.BackSide }),
  );
  tube.rotation.x = Math.PI / 2;
  tube.position.z = -0.05;
  const curve = radius * 2.6;
  const rim = Math.asin(radius / curve);
  const mirror = new THREE.Mesh(
    new THREE.SphereGeometry(curve, 48, 24, 0, 2 * Math.PI, 0, rim),
    new THREE.MeshStandardMaterial({
      color: "#a9c4d8",
      roughness: 0.06,
      metalness: 1,
      side: THREE.DoubleSide,
    }),
  );
  mirror.rotation.x = -Math.PI / 2;
  mirror.position.z = curve * Math.cos(rim) - 0.09;
  const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, radius * 0.045, 12, 72), dark);
  const hub = new THREE.Mesh(
    new THREE.CylinderGeometry(radius * 0.4, radius * 0.4, 0.045, 48),
    dark,
  );
  hub.rotation.x = Math.PI / 2;
  hub.position.z = -0.018;
  hub.castShadow = true;
  group.add(tube, mirror, ring, hub);
  return group;
}

/** The edges of every part, and the lines on them, as one set of line segments. */
function linesOf(parts: readonly Part[], material: THREE.LineBasicMaterial): THREE.LineSegments {
  const points: number[] = [];
  for (const { size, at, lines } of parts) {
    const box = new THREE.BoxGeometry(...size);
    const edges = new THREE.EdgesGeometry(box).translate(at.x, at.y, at.z);
    points.push(...edges.attributes.position.array);
    box.dispose();
    edges.dispose();
    for (const [from, to] of lines ?? []) points.push(...from.toArray(), ...to.toArray());
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(points, 3));
  return new THREE.LineSegments(geometry, material).computeLineDistances();
}

function hologramOf(parts: readonly Part[]): THREE.Group {
  const group = new THREE.Group();
  const skin = new THREE.MeshBasicMaterial({
    color: "#6cc4ff",
    transparent: true,
    opacity: 0.09,
    depthWrite: false,
    side: THREE.DoubleSide,
    toneMapped: false,
  });
  for (const { size, at } of parts) {
    const face = new THREE.Mesh(new THREE.BoxGeometry(...size), skin);
    face.position.copy(at);
    group.add(face);
  }
  const edges = new THREE.LineBasicMaterial({
    color: "#8fd2ff",
    transparent: true,
    opacity: 0.85,
    toneMapped: false,
    depthWrite: false,
  });
  group.add(linesOf(parts, edges));
  return group;
}

/**
 * Build a spacecraft from its model's own figures: the body, a wing either side of the +Y face, the
 * imager's opening on -Z when it has one, the S-band patch beside it, and the UHF tapes.
 */
export function buildSpacecraft(shape: SpacecraftShape): SpacecraftModel3d {
  const [sizeX, sizeY, sizeZ] = shape.sizeMm.map((mm) => mm / 1000);
  const [wingWidth, wingLength] = [
    shape.wingWidthMm / 1000 - 0.004,
    shape.wingLengthMm / 1000 - 0.008,
  ];
  const solid = new THREE.Group();
  const black = blackened();
  const brass = new THREE.MeshStandardMaterial({ color: "#b98a45", roughness: 0.3, metalness: 1 });
  const [down, back, left] = [Z.clone().negate(), Y.clone().negate(), X.clone().negate()];
  const add = (mesh: THREE.Mesh, at: THREE.Vector3) => {
    mesh.position.copy(at);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    solid.add(mesh);
  };

  // With an imager the core stops short of -Z, so its tube has somewhere to go.
  const coreLength = shape.hasImager ? sizeZ - 0.12 : sizeZ - 0.012;
  add(
    new THREE.Mesh(new THREE.BoxGeometry(sizeX - 0.008, sizeY - 0.008, coreLength), black),
    new THREE.Vector3(0, 0, shape.hasImager ? 0.055 : 0),
  );
  for (const x of [-1, 1]) {
    for (const y of [-1, 1]) {
      add(
        new THREE.Mesh(new THREE.BoxGeometry(0.0085, 0.0085, sizeZ), black),
        new THREE.Vector3(x * (sizeX / 2 - 0.004), y * (sizeY / 2 - 0.004), 0),
      );
    }
  }

  const faceLength = sizeZ - 0.012;
  const [faceX, faceY] = [sizeX - 0.018, sizeY - 0.018];
  const wide = sizeX > 0.15;
  const bodyRows = Math.floor((faceLength * 1000) / (wide ? 88 : 43));
  const bodyCells = cellPanel(faceX, faceLength, { rows: bodyRows, pairs: wide ? 2 : 0 });
  // On every long face "up" is the imager's end.
  lay(solid, sheet(faceX, faceLength, bodyCells, black), {
    x: X,
    y: down,
    at: new THREE.Vector3(0, sizeY / 2 - 0.001, 0),
  });
  lay(solid, sheet(faceX, faceLength, plate(faceX, faceLength), black), {
    x: left,
    y: down,
    at: new THREE.Vector3(0, -sizeY / 2 + 0.001, 0),
  });
  for (const side of [1, -1]) {
    lay(solid, sheet(faceY, faceLength, plate(faceY, faceLength), black), {
      x: side === 1 ? back : Y,
      y: down,
      at: new THREE.Vector3(side * (sizeX / 2 - 0.001), 0, 0),
    });
  }
  const [endX, endY] = [sizeX - 0.004, sizeY - 0.004];
  lay(solid, sheet(endX, endY, plate(endX, endY), black), {
    x: X,
    y: Y,
    at: new THREE.Vector3(0, 0, sizeZ / 2 - 0.004),
  });

  const front = new THREE.Vector3(0, 0, -sizeZ / 2);
  const body: Part = { size: [sizeX, sizeY, sizeZ], at: new THREE.Vector3() };
  const patchSize = Math.min(0.06, sizeX * 0.5, sizeY * 0.28);
  const patchAt = new THREE.Vector3(0, sizeY / 2 - patchSize / 2 - 0.006, -sizeZ / 2 - 0.002);
  if (shape.hasImager) {
    // The opening leaves room for the patch where the face is long enough to take both.
    const both = sizeY - patchSize - 0.02;
    const radius = 0.42 * Math.min(sizeX, both);
    const at = new THREE.Vector3(0, -sizeY / 2 + both / 2 + 0.004, -sizeZ / 2);
    const [halfX, halfY] = [endX / 2, endY / 2];
    const outline = new THREE.Shape();
    outline.moveTo(-halfX, -halfY);
    outline.lineTo(halfX, -halfY);
    outline.lineTo(halfX, halfY);
    outline.lineTo(-halfX, halfY);
    outline.closePath();
    outline.holes.push(new THREE.Path().absarc(0, at.y, radius, 0, 2 * Math.PI, true));
    const face = new THREE.Mesh(
      new THREE.ExtrudeGeometry(outline, { depth: 0.004, bevelEnabled: false, curveSegments: 48 }),
      new THREE.MeshStandardMaterial({ color: "#c3c8d3", roughness: 0.42, metalness: 0.55 }),
    );
    lay(solid, face, { x: left, y: Y, at: new THREE.Vector3(0, 0, -sizeZ / 2 + 0.003) });
    const opening = imagerOpening(radius);
    opening.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(left, Y, down));
    opening.position.copy(at);
    solid.add(opening);
    front.copy(at);
    body.lines = Array.from({ length: 40 }, (_, index) => {
      const point = (step: number) =>
        new THREE.Vector3(
          Math.cos((step * Math.PI) / 20) * radius,
          at.y + Math.sin((step * Math.PI) / 20) * radius,
          -sizeZ / 2,
        );
      return [point(index), point(index + 1)] as [THREE.Vector3, THREE.Vector3];
    });
  } else {
    lay(solid, sheet(endX, endY, plate(endX, endY), black), {
      x: left,
      y: Y,
      at: new THREE.Vector3(0, 0, -sizeZ / 2 + 0.004),
    });
  }
  lay(solid, sheet(patchSize, patchSize, patchMaterial(patchSize), black), {
    x: left,
    y: Y,
    at: patchAt,
  });

  const parts: Part[] = [body];
  const narrow = shape.wingWidthMm < 150;
  const wingRows = Math.floor((wingLength * 1000) / (narrow ? 43 : 82));
  const cells = cellPanel(wingWidth, wingLength, { rows: wingRows, pairs: narrow ? 0 : 2 });
  const wingBack = plate(wingWidth, wingLength);
  for (const side of [-1, 1]) {
    const at = new THREE.Vector3(side * (sizeX / 2 + 0.006 + wingWidth / 2), sizeY / 2 + 0.002, 0);
    lay(solid, sheet(wingWidth, wingLength, cells, wingBack), { x: X, y: down, at });
    const lines: [THREE.Vector3, THREE.Vector3][] = [
      [
        new THREE.Vector3(at.x, at.y, -wingLength / 2),
        new THREE.Vector3(at.x, at.y, wingLength / 2),
      ],
    ];
    for (let row = 1; row < wingRows; row++) {
      const z = -wingLength / 2 + (row * wingLength) / wingRows;
      lines.push([
        new THREE.Vector3(at.x - wingWidth / 2, at.y, z),
        new THREE.Vector3(at.x + wingWidth / 2, at.y, z),
      ]);
    }
    parts.push({ size: [wingWidth, 0.0002, wingLength], at, lines });
    for (const along of [-0.36, 0, 0.36]) {
      const hinge = new THREE.Mesh(new THREE.CylinderGeometry(0.0043, 0.0043, 0.03, 14), brass);
      hinge.rotation.x = Math.PI / 2;
      add(hinge, new THREE.Vector3(side * (sizeX / 2 + 0.002), sizeY / 2 - 0.001, along * sizeZ));
    }
    // One of the UHF antenna's two tapes, at the far end from the imager.
    const direction = new THREE.Vector3(side * 0.75, -0.62, 0.22).normalize();
    const tape = new THREE.Mesh(new THREE.CylinderGeometry(0.0011, 0.0011, 0.17, 8), brass);
    tape.quaternion.setFromUnitVectors(Y, direction);
    add(
      tape,
      new THREE.Vector3(
        side * (sizeX / 2 - 0.006),
        -sizeY / 2 + 0.006,
        sizeZ / 2 - 0.02,
      ).addScaledVector(direction, 0.085),
    );
  }

  const dashes = new THREE.LineDashedMaterial({
    color: "#6cc4ff",
    transparent: true,
    opacity: 0.85,
    toneMapped: false,
    depthWrite: false,
    dashSize: 0.014,
    gapSize: 0.009,
  });
  return {
    solid,
    hologram: hologramOf(parts),
    outline: linesOf(parts, dashes),
    parts,
    radius: Math.hypot(sizeX / 2 + wingWidth, sizeZ / 2) * 0.95,
    front,
  };
}

function disposeMaterial(material: THREE.Material) {
  for (const value of Object.values(material)) {
    if (value instanceof THREE.Texture) value.dispose();
  }
  material.dispose();
}

/** Free what an object and all under it hold on the graphics card; three.js never does. */
export function release(root: THREE.Object3D) {
  root.traverse((object) => {
    const { geometry, material } = object as Partial<THREE.Mesh>;
    geometry?.dispose();
    for (const each of [material].flat()) if (each) disposeMaterial(each);
  });
}
