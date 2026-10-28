/** The globe layers the Operator can switch on and off in the Map Layers panel. */
export type LayerSettings = {
  orbitPath: boolean;
  groundTrack: boolean;
  footprint: boolean;
  dayNight: boolean;
  groundStations: boolean;
  stationNames: boolean;
  graticule: boolean;
};

/** Every layer on: the default, and what Reset returns to. */
export const ALL_LAYERS_ON: LayerSettings = {
  orbitPath: true,
  groundTrack: true,
  footprint: true,
  dayNight: true,
  groundStations: true,
  stationNames: true,
  graticule: true,
};
