const STORAGE_KEY = "thrax.orbitTracking.layers";

/** The globe layers the Operator can switch on and off in the Map Layers panel. */
export type LayerSettings = {
  orbitPath: boolean;
  groundTrack: boolean;
  footprint: boolean;
  dayNight: boolean;
  groundStations: boolean;
  stationNames: boolean;
  countryBorders: boolean;
  countryNames: boolean;
  graticule: boolean;
  images: boolean;
  plannedCaptures: boolean;
};

/** Every layer on: the default, and what Reset returns to. */
export const ALL_LAYERS_ON: LayerSettings = {
  orbitPath: true,
  groundTrack: true,
  footprint: true,
  dayNight: true,
  groundStations: true,
  stationNames: true,
  countryBorders: true,
  countryNames: true,
  graticule: true,
  images: true,
  plannedCaptures: true,
};

/** What the globe actually draws: station names only appear with their stations. */
export function layersToDraw(settings: LayerSettings): LayerSettings {
  return { ...settings, stationNames: settings.groundStations && settings.stationNames };
}

/**
 * The layer settings saved on this browser. Unknown or broken values fall back to on, so a
 * layer added later starts visible and a stored setting from an older version still counts.
 */
export function readLayerSettings(): LayerSettings {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}");
    if (typeof stored !== "object" || stored === null) return ALL_LAYERS_ON;
    const settings = { ...ALL_LAYERS_ON };
    for (const layer of Object.keys(ALL_LAYERS_ON) as (keyof LayerSettings)[]) {
      const value = (stored as Record<string, unknown>)[layer];
      if (typeof value === "boolean") settings[layer] = value;
    }
    return settings;
  } catch {
    // Storage can be blocked, or hold something that isn't JSON; the defaults apply then.
    return ALL_LAYERS_ON;
  }
}

/** Remember the layer settings for the next visit; a storage failure only loses the memory. */
export function saveLayerSettings(settings: LayerSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Not remembering is harmless; the layers still switch for this visit.
  }
}
