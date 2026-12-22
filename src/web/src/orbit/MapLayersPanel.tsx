import { useId, useState } from "react";

import { ALL_LAYERS_ON, type LayerSettings } from "./layers";
import type { StationsLoad } from "./useStations";

const LAYERS: { layer: keyof LayerSettings; name: string; description: string }[] = [
  { layer: "orbitPath", name: "Orbit path", description: "The orbit as a ring, with a trail" },
  { layer: "groundTrack", name: "Ground track", description: "The previous and next orbit" },
  { layer: "footprint", name: "Footprint", description: "Where it is above the horizon" },
  { layer: "dayNight", name: "Day/night", description: "The side away from the Sun" },
  { layer: "groundStations", name: "Ground stations", description: "The six stations" },
  { layer: "stationNames", name: "Station names", description: "Names beside the stations" },
  { layer: "countryBorders", name: "Country borders", description: "Lines between countries" },
  { layer: "countryNames", name: "Country names", description: "Names where they fit" },
  { layer: "graticule", name: "Graticule", description: "10° latitude and longitude grid" },
  { layer: "images", name: "Images", description: "Footprints of the last 24 hours' Images" },
  {
    layer: "plannedCaptures",
    name: "Planned captures",
    description: "Where uplinked plans will capture, and when",
  },
];

type MapLayersPanelProps = {
  settings: LayerSettings;
  stationsStatus: StationsLoad["status"];
  onChange: (settings: LayerSettings) => void;
};

function LayersIcon() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round">
        <path d="m12 2.5 9.5 4.8-9.5 4.8-9.5-4.8z" />
        <path d="m2.5 12 9.5 4.8 9.5-4.8" />
        <path d="m2.5 16.7 9.5 4.8 9.5-4.8" />
      </g>
    </svg>
  );
}

/** The Map Layers panel, folded by default: one switch per globe layer. */
export function MapLayersPanel({ settings, stationsStatus, onChange }: MapLayersPanelProps) {
  const [open, setOpen] = useState(false);
  const panelId = useId();

  return (
    <div className="map-layers">
      <button
        type="button"
        className="surface map-layers-toggle"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(!open)}
      >
        <LayersIcon />
        Map layers
      </button>
      {open && (
        <section id={panelId} className="surface map-layers-panel" aria-label="Map layers">
          <div className="map-layers-head">
            <h2>Map layers</h2>
            <button
              type="button"
              className="button small"
              aria-label="Reset layers"
              onClick={() => onChange(ALL_LAYERS_ON)}
            >
              Reset
            </button>
          </div>
          <ul>
            {LAYERS.map(({ layer, name, description }) => (
              <li key={layer}>
                <label className="layer-row">
                  <span className="layer-text">
                    <span className="layer-name">{name}</span>
                    <span className="layer-description">{description}</span>
                  </span>
                  <span className="switch">
                    <input
                      type="checkbox"
                      checked={settings[layer]}
                      onChange={(event) => onChange({ ...settings, [layer]: event.target.checked })}
                    />
                    <span aria-hidden="true" />
                  </span>
                </label>
                {layer === "groundStations" && stationsStatus === "unavailable" && (
                  <p className="layer-problem" role="status">
                    Stations unavailable: Flight Dynamics isn't responding. Retrying.
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
