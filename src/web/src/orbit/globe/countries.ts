import { geoArea, geoBounds, geoCentroid, geoContains } from "d3-geo";
import type { Feature, MultiLineString, MultiPolygon, Polygon } from "geojson";
import { feature, mesh } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import countriesTopology from "world-atlas/countries-110m.json";

/** Where a country's name goes on the globe, and how much of the Earth the country covers. */
export type CountryLabelPoint = {
  name: string;
  longitudeDeg: number;
  latitudeDeg: number;
  /** The whole country's area, in steradians; a larger country's name wins an overlap. */
  areaSteradians: number;
};

type CountryProperties = { name: string };

const TOPOLOGY = countriesTopology as unknown as Topology<{
  countries: GeometryCollection<CountryProperties>;
}>;

// Points tried across a piece of land whose centroid falls outside it, per side.
const INTERIOR_GRID_STEPS = 16;

/** The borders between countries, without the coastline: the land outline already draws that. */
export const COUNTRY_BORDERS: MultiLineString = mesh(
  TOPOLOGY,
  TOPOLOGY.objects.countries,
  (a, b) => a !== b,
);

function polygonsOf(geometry: Polygon | MultiPolygon): Polygon[] {
  if (geometry.type === "Polygon") return [geometry];
  return geometry.coordinates.map((coordinates) => ({ type: "Polygon", coordinates }));
}

/**
 * A point inside the polygon, as near its centroid as can be found. The centroid of a
 * crescent-shaped piece of land falls outside it; then the nearest point of a grid over its
 * bounds that is inside is used.
 */
function interiorPoint(polygon: Polygon): [number, number] {
  const centroid = geoCentroid(polygon);
  if (geoContains(polygon, centroid)) return centroid;
  const [[west, south], [east, north]] = geoBounds(polygon);
  // A polygon across the antimeridian has its east bound below its west one.
  const width = east >= west ? east - west : east + 360 - west;
  let best = centroid;
  let bestDistance = Number.POSITIVE_INFINITY;
  for (let column = 0; column <= INTERIOR_GRID_STEPS; column++) {
    for (let row = 0; row <= INTERIOR_GRID_STEPS; row++) {
      const point: [number, number] = [
        west + (width * column) / INTERIOR_GRID_STEPS,
        south + ((north - south) * row) / INTERIOR_GRID_STEPS,
      ];
      if (!geoContains(polygon, point)) continue;
      const distance = Math.hypot(point[0] - centroid[0], point[1] - centroid[1]);
      if (distance < bestDistance) {
        best = point;
        bestDistance = distance;
      }
    }
  }
  return best;
}

function labelPointOf(country: Feature<Polygon | MultiPolygon, CountryProperties>) {
  // The largest piece of land carries the name, so France's sits in France, not out at sea
  // between Europe and French Guiana.
  const largest = polygonsOf(country.geometry).reduce((a, b) => (geoArea(b) > geoArea(a) ? b : a));
  const [longitudeDeg, latitudeDeg] = interiorPoint(largest);
  return {
    name: country.properties.name,
    longitudeDeg,
    latitudeDeg,
    areaSteradians: geoArea(country),
  };
}

/** Each named country's label point, largest country first; worked out once, at load. */
export const COUNTRY_LABEL_POINTS: readonly CountryLabelPoint[] = feature(
  TOPOLOGY,
  TOPOLOGY.objects.countries,
)
  .features.filter(
    (country): country is Feature<Polygon | MultiPolygon, CountryProperties> =>
      country.geometry !== null && Boolean(country.properties?.name),
  )
  .map(labelPointOf)
  .sort((a, b) => b.areaSteradians - a.areaSteradians);
