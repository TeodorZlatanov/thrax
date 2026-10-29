import { geoContains } from "d3-geo";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import countriesTopology from "world-atlas/countries-110m.json";
import { describe, expect, it } from "vitest";

import { COUNTRY_BORDERS, COUNTRY_LABEL_POINTS } from "./countries";

const topology = countriesTopology as unknown as Topology<{
  countries: GeometryCollection<{ name: string }>;
}>;
const countries = feature(topology, topology.objects.countries).features;

function labelPoint(name: string) {
  const point = COUNTRY_LABEL_POINTS.find((country) => country.name === name);
  if (!point) throw new Error(`no label point for ${name}`);
  return point;
}

describe("the country label points", () => {
  it("put France's name in Europe, not between France and French Guiana", () => {
    const france = labelPoint("France");

    expect(france.longitudeDeg).toBeGreaterThan(-5);
    expect(france.longitudeDeg).toBeLessThan(8);
    expect(france.latitudeDeg).toBeGreaterThan(42);
    expect(france.latitudeDeg).toBeLessThan(51);
  });

  it("put Bulgaria's name in Bulgaria", () => {
    const bulgaria = labelPoint("Bulgaria");

    expect(bulgaria.longitudeDeg).toBeCloseTo(25.2, 0);
    expect(bulgaria.latitudeDeg).toBeCloseTo(42.7, 0);
  });

  it("lie inside their own country, every one", () => {
    const outside = COUNTRY_LABEL_POINTS.filter((point) => {
      const country = countries.find((candidate) => candidate.properties.name === point.name);
      return !country || !geoContains(country, [point.longitudeDeg, point.latitudeDeg]);
    }).map((point) => point.name);

    expect(outside).toEqual([]);
  });

  it("come largest country first", () => {
    expect(COUNTRY_LABEL_POINTS[0].name).toBe("Russia");
    const areas = COUNTRY_LABEL_POINTS.map((point) => point.areaSteradians);
    expect(areas).toEqual([...areas].sort((a, b) => b - a));
  });
});

describe("the country borders", () => {
  it("are lines between countries, not the coastline", () => {
    expect(COUNTRY_BORDERS.type).toBe("MultiLineString");
    expect(COUNTRY_BORDERS.coordinates.length).toBeGreaterThan(100);
  });
});
