import type { Topology } from "topojson-specification";

/** A ring of land as (longitude, latitude) in degrees, its first point last again. */
export type Ring = readonly (readonly [number, number])[];
/** One piece of land: its outline, then any holes. */
export type Land = readonly Ring[];
/** A country with every piece of its land. */
export type NamedLand = { name: string; land: readonly Land[] };

/** The atlas unpacked: its arcs, how many countries share each, and each country's land. */
export type EarthMap = {
  arcs: readonly Ring[];
  /** An arc two countries share is a border; one country's alone is a coast. */
  uses: readonly number[];
  countries: readonly NamedLand[];
};

type CountryGeometry = {
  type: string;
  arcs?: unknown;
  properties?: { name?: string };
};

/** Unpack the world-atlas countries topology, which keeps each point as a step from the last. */
export function unpackAtlas(topology: Topology): EarthMap {
  const { scale, translate } = topology.transform ?? { scale: [1, 1], translate: [0, 0] };
  const arcs = topology.arcs.map((arc) => {
    let [x, y] = [0, 0];
    return arc.map(([dx, dy]): [number, number] => {
      x += dx;
      y += dy;
      return [x * scale[0] + translate[0], y * scale[1] + translate[1]];
    });
  });
  const uses = arcs.map(() => 0);
  // A negative index is its complement's arc, run backwards.
  const ring = (indexes: readonly number[]): Ring =>
    indexes.flatMap((index, place) => {
      const arc = index < 0 ? ~index : index;
      uses[arc] += 1;
      const points = index < 0 ? arcs[arc].toReversed() : arcs[arc];
      return place === 0 ? points : points.slice(1);
    });
  // The atlas names its countries, which the general type of a topology doesn't say.
  const collection = topology.objects.countries as unknown as { geometries: CountryGeometry[] };
  const countries = collection.geometries.flatMap((geometry) => {
    const polygons =
      geometry.type === "Polygon"
        ? [geometry.arcs as number[][]]
        : geometry.type === "MultiPolygon"
          ? (geometry.arcs as number[][][])
          : [];
    const land = polygons.map((polygon) => polygon.map(ring));
    return land.length > 0 ? [{ name: geometry.properties?.name ?? "", land }] : [];
  });
  return { arcs, uses, countries };
}

/** Undo the jump at the date line, so a ring is one run of longitudes. */
export function unwrapRing(ring: Ring): Ring {
  let offset = 0;
  const run = ring.map(([longitude, latitude], index): [number, number] => {
    if (index > 0) {
      const step = longitude - ring[index - 1][0];
      if (step > 180) offset -= 360;
      else if (step < -180) offset += 360;
    }
    return [longitude + offset, latitude];
  });
  const [first, last] = [run[0], run[run.length - 1]];
  // Antarctica's coast goes right round, so it closes along the pole.
  if (Math.abs(last[0] - first[0]) > 300) run.push([last[0], -90], [first[0], -90]);
  return run;
}
