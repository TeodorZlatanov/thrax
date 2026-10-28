import { useEffect, useRef } from "react";

import type { GroundStation, Provenance } from "./flightDynamicsApi";
import { formatLatitude, formatLongitude } from "./formatPosition";

type StationCardProps = {
  station: GroundStation;
  x: number;
  y: number;
  onClose: () => void;
};

function Source({ label, source }: { label: string; source: Provenance }) {
  return (
    <li>
      <span className="station-card-source-label">{label}:</span>{" "}
      {source.url ? (
        <a href={source.url} target="_blank" rel="noreferrer">
          {source.name}
        </a>
      ) : (
        source.name
      )}
    </li>
  );
}

/** A station's card: where it is, what it can hear, and where each value came from. */
export function StationCard({ station, x, y, onClose }: StationCardProps) {
  const cardRef = useRef<HTMLElement>(null);
  const headingId = `station-card-${station.id}`;
  const { location, altitude, elevation_mask: mask, bands } = station;
  const approximate = (flag: boolean) => (flag ? " (approximate)" : "");

  useEffect(() => {
    cardRef.current?.focus();
  }, [station.id]);

  useEffect(() => {
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      // Esc closes the card only, not a look-ahead preview behind it.
      event.preventDefault();
      onClose();
    };
    const closeOnClickElsewhere = (event: PointerEvent) => {
      const target = event.target as Element | null;
      if (cardRef.current?.contains(target) || target?.closest(".station-button")) return;
      onClose();
    };
    // Capture runs before the look-ahead slider's own Esc listener on the document.
    document.addEventListener("keydown", closeOnEscape, { capture: true });
    document.addEventListener("pointerdown", closeOnClickElsewhere);
    return () => {
      document.removeEventListener("keydown", closeOnEscape, { capture: true });
      document.removeEventListener("pointerdown", closeOnClickElsewhere);
    };
  }, [onClose]);

  return (
    <section
      ref={cardRef}
      className="glass station-card"
      role="dialog"
      aria-labelledby={headingId}
      tabIndex={-1}
      style={{ left: x + 16, top: y - 16 }}
    >
      <h2 id={headingId}>{station.name}</h2>
      <dl>
        <div>
          <dt>LAT</dt>
          <dd className="mono">{formatLatitude(location.latitude_deg)}</dd>
        </div>
        <div>
          <dt>LON</dt>
          <dd className="mono">{formatLongitude(location.longitude_deg)}</dd>
        </div>
        <div>
          <dt>ALT</dt>
          <dd className="mono">{Math.round(altitude.metres)} m</dd>
        </div>
        <div>
          <dt>MASK</dt>
          <dd className="mono">{mask.degrees}°</dd>
        </div>
        <div className="station-card-bands">
          <dt>BANDS</dt>
          <dd>{bands.names.length > 0 ? bands.names.join(", ") : "Not published"}</dd>
        </div>
      </dl>
      <h3>Sources</h3>
      <ul className="station-card-sources">
        <Source label={`Location${approximate(location.approximate)}`} source={location.source} />
        <Source label={`Altitude${approximate(altitude.approximate)}`} source={altitude.source} />
        <Source label="Elevation mask" source={mask.source} />
        <Source label="Bands" source={bands.source} />
      </ul>
    </section>
  );
}
