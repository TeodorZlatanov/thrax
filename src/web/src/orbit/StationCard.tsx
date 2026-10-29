import { useEffect, useLayoutEffect, useRef, useState } from "react";

import type { GroundStation, Provenance } from "./flightDynamicsApi";
import { SCREEN_PATHS } from "../shell/screens";
import { formatLatitude, formatLongitude } from "./formatPosition";
import { STATION_STATUS_TONES, type StationStatusKind } from "../stations/stationStatus";

// The screen's free space, matching the layout in OrbitTracking.css and PassPanel.css.
const TOP_BAR_ROOM = 104;
const EDGE_GAP = 24;
const PASS_PANEL_ROOM = 24 + 340 + 16;

type StationCardProps = {
  station: GroundStation;
  x: number;
  y: number;
  status: StationStatusKind;
  /** The status as words, or null while it is unknown. */
  statusLine: string | null;
  /** The station's next pass, or the one in progress, as one line. */
  nextPass: string;
  onClose: () => void;
  onOpenGroundStations: (stationId: string) => void;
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
export function StationCard({
  station,
  x,
  y,
  status,
  statusLine,
  nextPass,
  onClose,
  onOpenGroundStations,
}: StationCardProps) {
  const cardRef = useRef<HTMLElement>(null);
  const headingId = `station-card-${station.id}`;
  const { location, altitude, elevation_mask: mask, bands } = station;
  const approximate = (flag: boolean) => (flag ? " (approximate)" : "");

  const [position, setPosition] = useState({ left: x + 16, top: y - 16 });

  // Keep the card inside the screen's free space: below the top bar, above the bottom edge, and
  // left of the pass panel. Measured after layout, since its height depends on its text.
  useLayoutEffect(() => {
    const card = cardRef.current;
    const screen = card?.offsetParent;
    if (!card || !(screen instanceof HTMLElement)) return;
    const right = screen.clientWidth - PASS_PANEL_ROOM - card.offsetWidth;
    const bottom = screen.clientHeight - EDGE_GAP - card.offsetHeight;
    setPosition({
      left: Math.max(EDGE_GAP, Math.min(x + 16, right)),
      top: Math.max(TOP_BAR_ROOM, Math.min(y - 16, bottom)),
    });
  }, [x, y, station.id]);

  useEffect(() => {
    // The card is placed inside the screen, so focusing it must not scroll the page.
    cardRef.current?.focus({ preventScroll: true });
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
      style={position}
    >
      <h2 id={headingId}>{station.name}</h2>
      {statusLine && (
        <p className="station-card-status">
          <span className={`status-dot ${STATION_STATUS_TONES[status]}`} aria-hidden="true" />
          {statusLine}
        </p>
      )}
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
        <div className="station-card-wide">
          <dt>NEXT PASS</dt>
          <dd className="mono">{nextPass}</dd>
        </div>
      </dl>
      <h3>Sources</h3>
      <ul className="station-card-sources">
        <Source label={`Location${approximate(location.approximate)}`} source={location.source} />
        <Source label={`Altitude${approximate(altitude.approximate)}`} source={altitude.source} />
        <Source label="Elevation mask" source={mask.source} />
        <Source label="Bands" source={bands.source} />
      </ul>
      <a
        className="station-card-ground-stations"
        href={SCREEN_PATHS["ground-stations"]}
        onClick={(event) => {
          if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
          event.preventDefault();
          onOpenGroundStations(station.id);
        }}
      >
        Ground Stations
      </a>
    </section>
  );
}
