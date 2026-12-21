import type { Topology } from "topojson-specification";
import atlas from "world-atlas/countries-50m.json";

import { nameCountries } from "./countries";
import { unpackAtlas } from "./earthMap";

export { countryAt } from "./countries";
export { SpacecraftScene } from "./SpacecraftScene";

/** The Earth's map and its countries, worked out once. This module is loaded only with the view. */
export const EARTH = (() => {
  // TypeScript reads the JSON's own shape, wider than the topology it is.
  const map = unpackAtlas(atlas as unknown as Topology);
  return { map, countries: nameCountries(map.countries) };
})();
