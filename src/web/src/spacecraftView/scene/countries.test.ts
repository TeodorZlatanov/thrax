import type { Topology } from "topojson-specification";
import { describe, expect, it } from "vitest";
import atlas from "world-atlas/countries-50m.json";

import { countryAt, nameCountries } from "./countries";
import { unpackAtlas } from "./earthMap";

const map = unpackAtlas(atlas as unknown as Topology);
const countries = nameCountries(map.countries);

describe("the country below", () => {
  it.each([
    ["Sofia", 42.7, 23.32, "Bulgaria"],
    ["Svalbard, inland", 77.9, 16.5, "Norway"],
    ["Punta Arenas", -53.0, -70.9, "Chile"],
    ["Suva, by the date line", -17.8, 178.1, "Fiji"],
    ["Chukotka, past the date line", 66.5, -174.5, "Russia"],
    ["Lesotho, inside another country", -29.6, 28.2, "Lesotho"],
    ["the South Pole", -89.5, 10, "Antarctica"],
  ])("%s is in its country", (_, latitude, longitude, name) => {
    expect(countryAt(countries, latitude, longitude)).toBe(name);
  });

  it("is none over open water", () => {
    expect(countryAt(countries, 0, -30)).toBeNull();
    expect(countryAt(countries, -40, 170)).toBeNull();
  });
});

describe("country names", () => {
  it("go inside their own country", () => {
    const bulgaria = countries.find(({ name }) => name === "Bulgaria");

    expect(bulgaria?.spots.length).toBeGreaterThan(1);
    for (const spot of bulgaria?.spots ?? []) {
      expect(countryAt(countries, spot.latitudeDeg, spot.longitudeDeg)).toBe("Bulgaria");
    }
  });

  it("come largest country first, so its name wins", () => {
    expect(countries[0].name).toMatch(/Russia|Antarctica/);
    expect(
      countries.every((country, index) => index === 0 || country.area <= countries[index - 1].area),
    ).toBe(true);
  });

  it("tell a border from a coast by how many countries share it", () => {
    expect(new Set(map.uses)).toEqual(new Set([1, 2]));
  });
});
