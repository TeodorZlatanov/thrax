import { type NamedLand, type Ring, unwrapRing } from "./earthMap";

const RADIANS = Math.PI / 180;

/** A place a country's name may be written, in degrees. */
export type NameSpot = { latitudeDeg: number; longitudeDeg: number };

type Piece = {
  rings: readonly Ring[];
  area: number;
  box: readonly [number, number, number, number];
};

/** A country as the 3D view names it: where it lies, and where its name may go, best first. */
export type NamedCountry = {
  name: string;
  pieces: readonly Piece[];
  area: number;
  /** Several, so its name stays in view as the ground passes under the spacecraft. */
  spots: readonly NameSpot[];
};

function ringArea(ring: Ring): number {
  let sum = 0;
  for (let index = 1; index < ring.length; index++) {
    const [[a, b], [c, d]] = [ring[index - 1], ring[index]];
    sum += ((c - a) * RADIANS * (Math.sin(d * RADIANS) + Math.sin(b * RADIANS))) / 2;
  }
  return Math.abs(sum);
}

function inRing(ring: Ring, x: number, y: number): boolean {
  let inside = false;
  for (let index = 0, before = ring.length - 1; index < ring.length; before = index++) {
    const [[a, b], [c, d]] = [ring[index], ring[before]];
    if (b > y !== d > y && x < ((c - a) * (y - b)) / (d - b) + a) inside = !inside;
  }
  return inside;
}

function inPiece({ rings, box }: Piece, longitudeDeg: number, latitudeDeg: number): boolean {
  if (latitudeDeg < box[1] || latitudeDeg > box[3]) return false;
  // An unwrapped piece may lie a whole turn along from the longitude asked.
  return [0, 360, -360].some((shift) => {
    const longitude = longitudeDeg + shift;
    return (
      longitude >= box[0] &&
      longitude <= box[2] &&
      inRing(rings[0], longitude, latitudeDeg) &&
      !rings.slice(1).some((hole) => inRing(hole, longitude, latitudeDeg))
    );
  });
}

function pieceOf(land: readonly Ring[]): Piece {
  const unwrapped = land.map(unwrapRing);
  // Antarctica's first ring is a line along the pole; its coast is the second.
  const rings =
    unwrapped.length > 1 && ringArea(unwrapped[0]) < 1e-6 ? unwrapped.slice(1) : unwrapped;
  const longitudes = rings[0].map(([longitude]) => longitude);
  const latitudes = rings[0].map(([, latitude]) => latitude);
  return {
    rings,
    area: ringArea(rings[0]),
    box: [
      Math.min(...longitudes),
      Math.min(...latitudes),
      Math.max(...longitudes),
      Math.max(...latitudes),
    ],
  };
}

const MOST_SPOTS = 40;

/** Places well inside a piece of land, the one furthest from its edge first. */
function spotsIn(piece: Piece): NameSpot[] {
  const [west, south, east, north] = piece.box;
  const span = Math.max(east - west, north - south);
  const step = Math.max(0.12, Math.min(3, span / 12));
  const apart = Math.max(0.9, Math.min(5, span / 6));
  const found: { longitude: number; latitude: number; clear: number }[] = [];
  for (let latitude = south + step / 2; latitude < north; latitude += step) {
    const narrowing = Math.cos(latitude * RADIANS);
    for (let longitude = west + step / 2; longitude < east; longitude += step) {
      if (!inPiece(piece, longitude, latitude)) continue;
      let nearest = Number.POSITIVE_INFINITY;
      for (const [x, y] of piece.rings[0]) {
        nearest = Math.min(nearest, ((x - longitude) * narrowing) ** 2 + (y - latitude) ** 2);
      }
      found.push({ longitude, latitude, clear: Math.sqrt(nearest) });
    }
  }
  found.sort((a, b) => b.clear - a.clear);
  if (found.length === 0) {
    return [{ longitudeDeg: (west + east) / 2, latitudeDeg: (south + north) / 2 }];
  }
  const kept: typeof found = [];
  for (const spot of found) {
    if (kept.length === MOST_SPOTS) break;
    const roomy = kept.length === 0 || spot.clear > 0.2;
    const free = kept.every(
      (other) =>
        Math.hypot(
          (other.longitude - spot.longitude) * Math.cos(spot.latitude * RADIANS),
          other.latitude - spot.latitude,
        ) > apart,
    );
    if (roomy && free) kept.push(spot);
  }
  return kept.map(({ longitude, latitude }) => ({
    longitudeDeg: longitude,
    latitudeDeg: latitude,
  }));
}

/** Every named country, largest first, with where its name may go. */
export function nameCountries(countries: readonly NamedLand[]): NamedCountry[] {
  return countries
    .filter(({ name }) => name !== "")
    .map(({ name, land }) => {
      const pieces = land.map(pieceOf);
      const largest = pieces.reduce((a, b) => (b.area > a.area ? b : a));
      return {
        name,
        pieces,
        area: pieces.reduce((sum, piece) => sum + piece.area, 0),
        spots: spotsIn(largest),
      };
    })
    .sort((a, b) => b.area - a.area);
}

/** The country at a point, or null over open water. */
export function countryAt(
  countries: readonly NamedCountry[],
  latitudeDeg: number,
  longitudeDeg: number,
): string | null {
  const found = countries.find((country) =>
    country.pieces.some((piece) => inPiece(piece, longitudeDeg, latitudeDeg)),
  );
  return found?.name ?? null;
}
