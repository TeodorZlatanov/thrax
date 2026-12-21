import type { Place } from "../pictureApi";

/** One square of NASA's map: its level, its row from the north and its column from 180° west. */
export type TileId = { level: number; row: number; column: number };

const COARSEST = 3;
const FINEST = 7;
/** More than this at one level, and the next coarser one is enough for the screen. */
const MOST_AT_A_LEVEL = 34;

/** A tile's side, in degrees: 36° at level 3, 2.25° at level 7. */
export function tileDegrees(level: number): number {
  return 288 / 2 ** level;
}

/** A tile's name in `ops`'s address, and in the tiles held. */
export function tileKey({ level, row, column }: TileId): string {
  return `${level}/${row}/${column}`;
}

/** The tile a place lies on. */
export function tileAt({ latitudeDeg, longitudeDeg }: Place, level: number): TileId {
  const size = tileDegrees(level);
  const [rows, columns] = [180 / size, 360 / size];
  return {
    level,
    row: Math.min(rows - 1, Math.floor((90 - latitudeDeg) / size)),
    column: (Math.floor((longitudeDeg + 180) / size) + columns) % columns,
  };
}

function tilesAt(seen: readonly Place[], level: number): TileId[] {
  const tiles = seen.map((place) => tileAt(place, level));
  return [...new Map(tiles.map((tile) => [tileKey(tile), tile])).values()];
}

/**
 * The tiles that cover the places seen, in the order to ask for them: the coarsest level, which is
 * soon there, then the finest that needs no more than a sensible number.
 */
export function tilesFor(seen: readonly Place[]): TileId[] {
  const coarse = tilesAt(seen, COARSEST);
  for (let level = FINEST; level > COARSEST; level--) {
    const fine = tilesAt(seen, level);
    if (fine.length <= MOST_AT_A_LEVEL) return [...coarse, ...fine];
  }
  return coarse;
}
