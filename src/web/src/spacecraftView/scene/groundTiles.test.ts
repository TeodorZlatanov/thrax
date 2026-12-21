import { describe, expect, it } from "vitest";

import { tileAt, tileKey, tilesFor } from "./groundTiles";

const place = (latitudeDeg: number, longitudeDeg: number) => ({ latitudeDeg, longitudeDeg });

/** A square of places `side` degrees wide. */
function around(latitudeDeg: number, longitudeDeg: number, side: number) {
  const steps = [-0.5, -0.25, 0, 0.25, 0.5];
  return steps.flatMap((north) =>
    steps.map((east) => {
      const longitude = longitudeDeg + east * side;
      return place(latitudeDeg + north * side, ((longitude + 540) % 360) - 180);
    }),
  );
}

describe("the tile a place lies on", () => {
  it("counts rows from the north and columns from 180° west", () => {
    expect(tileKey(tileAt(place(42.7, 23.3), 7))).toBe("7/21/90");
    expect(tileKey(tileAt(place(42.7, 23.3), 3))).toBe("3/1/5");
  });

  it("stays on the map at its corners", () => {
    expect(tileKey(tileAt(place(90, -180), 7))).toBe("7/0/0");
    expect(tileKey(tileAt(place(-90, 179.99), 7))).toBe("7/79/159");
    expect(tileKey(tileAt(place(-90, 180), 7))).toBe("7/79/0");
  });
});

describe("the tiles for what is on the screen", () => {
  it("asks for the coarse one first, then the finest, none twice", () => {
    const tiles = tilesFor(around(42.7, 23.3, 3)).map(tileKey);

    expect(tiles[0]).toBe("3/1/5");
    expect(tiles.slice(1).every((key) => key.startsWith("7/"))).toBe(true);
    expect(new Set(tiles).size).toBe(tiles.length);
  });

  it("takes a coarser level when the finest would need too many", () => {
    const wide = Array.from({ length: 40 }, (_, step) => place(0, step * 2.25 - 45));

    const levels = new Set(tilesFor(wide).map(({ level }) => level));

    expect(levels).toEqual(new Set([3, 6]));
  });

  it("covers both sides of the date line", () => {
    const columns = tilesFor(around(0.5, 179.9, 2))
      .filter(({ level }) => level === 7)
      .map(({ column }) => column);

    expect(columns).toContain(0);
    expect(columns).toContain(159);
  });

  it("asks for nothing when no ground is seen", () => {
    expect(tilesFor([])).toEqual([]);
  });
});
