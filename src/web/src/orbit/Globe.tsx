import { useCallback, useEffect, useRef, useState } from "react";

import { SPACECRAFT_COLOURS, type SpacecraftIdentity } from "../mission/fleetApi";
import type { GroundStation, SpacecraftState } from "./flightDynamicsApi";
import { formatLatitude, formatLongitude } from "./formatPosition";
import {
  type GlobeFootprint,
  type GlobeOtherSpacecraft,
  type GlobePlannedCapture,
  type GlobeSelectedPass,
  type GlobeSun,
  drawGlobe,
  drawStars,
  stationIsShown,
} from "./globe/drawGlobe";
import { type GlobeView, projectAboveEarth } from "./globe/projection";
import type { Ring, SplitTrack } from "./globe/track";
import type { LayerSettings } from "./layers";
import { StationCard } from "./StationCard";
import type { StationStatusKind } from "../stations/stationStatus";

// Before the first position arrives, the globe faces the mock's opening view.
const OPENING_CENTRE = { longitude: 28, latitude: 24 };
const MIN_ZOOM = 0.6;
const MAX_ZOOM = 1.8;
// Degrees the globe turns per pixel dragged, at zoom 1.
const DRAG_DEGREES_PER_PIXEL = 0.22;
// Room under the top bar, so the globe sits in the space left below it.
const TOP_BAR_OFFSET = 30;
// The pass panel covers this much of the right side, so the globe centres in what is left.
const PASS_PANEL_WIDTH = 340;
// The size of the invisible button over each station dot.
const STATION_BUTTON_PX = 22;
const EARTH_RADIUS_KM = 6378.137;

type ViewState = { centreLongitude: number; centreLatitude: number; zoom: number };

type GlobeProps = {
  /** The Active spacecraft, whose position `state` is. */
  active: SpacecraftIdentity;
  /** The rest of the fleet, with the one pointed at. */
  others: readonly GlobeOtherSpacecraft[];
  /** The pointer or the keyboard is on another spacecraft, by catalogue number; null off it. */
  onPointAt: (noradId: number | null) => void;
  /** Make another spacecraft the Active one. */
  onActivate: (noradId: number) => void;
  state: SpacecraftState | null;
  stale: boolean;
  sun: GlobeSun | null;
  track: SplitTrack | null;
  ring: Ring | null;
  stations: readonly GroundStation[];
  layers: LayerSettings;
  /** The ids of the stations in a pass right now, joined to the spacecraft by a line. */
  contacts: readonly string[];
  selectedPass: GlobeSelectedPass | null;
  follow: boolean;
  onFollowChange: (follow: boolean) => void;
  /** Each station's Station status, by station id, for its marker colour. */
  stationStatuses: ReadonlyMap<string, StationStatusKind>;
  /** The status line for a station's card, or null while the status is unknown. */
  stationStatusLine: (stationId: string) => string | null;
  /** The "Next pass" line for a station's card. */
  stationNextPass: (stationId: string) => string;
  /** A station to turn to with its card open; `onStationShown` says it has been. */
  stationToShow: string | null;
  onStationShown: () => void;
  onOpenGroundStations: (stationId: string) => void;
  /** The Images of the last 24 hours, the one asked for from S15 drawn brighter. */
  footprints: readonly GlobeFootprint[];
  plannedCaptures: readonly GlobePlannedCapture[];
  /** An Image to turn to, asked for from S15: its number and its centre as [lon, lat]. */
  imageToShow: { number: number; centre: [number, number] } | null;
  onImageShown: () => void;
};

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

function globeViewFor(size: { width: number; height: number }, view: ViewState): GlobeView {
  return {
    centreX: (size.width - PASS_PANEL_WIDTH) / 2,
    centreY: size.height / 2 + TOP_BAR_OFFSET,
    radius: Math.min(size.height * 0.4, size.width * 0.3) * view.zoom,
    centreLongitude: view.centreLongitude,
    centreLatitude: view.centreLatitude,
  };
}

function sharpCanvas(canvas: HTMLCanvasElement, width: number, height: number) {
  // Draw at device resolution, capped at 2x as in the mock, so lines stay crisp.
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  const pixelsWide = Math.round(width * scale);
  const pixelsHigh = Math.round(height * scale);
  // Setting a canvas's size throws its memory away, even when the size is the same.
  if (canvas.width !== pixelsWide) canvas.width = pixelsWide;
  if (canvas.height !== pixelsHigh) canvas.height = pixelsHigh;
  const context = canvas.getContext("2d");
  context?.setTransform(scale, 0, 0, scale, 0, 0);
  return context;
}

/** The Earth in the mock's style, with the fleet on it, which the operator can turn and zoom. */
export function Globe({
  active,
  others,
  onPointAt,
  onActivate,
  state,
  stale,
  sun,
  track,
  ring,
  stations,
  layers,
  contacts,
  selectedPass,
  follow,
  onFollowChange,
  stationStatuses,
  stationStatusLine,
  stationNextPass,
  stationToShow,
  onStationShown,
  onOpenGroundStations,
  footprints,
  plannedCaptures,
  imageToShow,
  onImageShown,
}: GlobeProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const starsRef = useRef<HTMLCanvasElement>(null);
  const globeRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ x: number; y: number; start: ViewState } | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [view, setView] = useState<ViewState>({
    centreLongitude: OPENING_CENTRE.longitude,
    centreLatitude: OPENING_CENTRE.latitude,
    zoom: 1,
  });
  const [framedSpacecraft, setFramedSpacecraft] = useState(false);
  const [openStationId, setOpenStationId] = useState<string | null>(null);
  const stationButtonsRef = useRef(new Map<string, HTMLButtonElement>());

  // While following, and once on the first position, the view turns to face the spacecraft.
  const faceSpacecraft = state !== null && (follow || !framedSpacecraft);
  const shownView: ViewState =
    faceSpacecraft && state
      ? { ...view, centreLongitude: state.longitude_deg, centreLatitude: state.latitude_deg }
      : view;

  if (state && !framedSpacecraft) {
    setFramedSpacecraft(true);
    setView(shownView);
  }

  // A newly expanded pass may be on the far side, so the globe turns to the middle of its track,
  // which is about where it climbs highest. That stops following, as a drag does.
  const selectedPassId = selectedPass?.id ?? null;
  const facedPassRef = useRef<string | null>(null);
  useEffect(() => {
    if (!selectedPass || facedPassRef.current === selectedPass.id) {
      facedPassRef.current = selectedPassId;
      return;
    }
    facedPassRef.current = selectedPass.id;
    const [longitude, latitude] = selectedPass.track[Math.floor(selectedPass.track.length / 2)];
    setView((current) => ({ ...current, centreLongitude: longitude, centreLatitude: latitude }));
    if (follow) onFollowChange(false);
  }, [selectedPassId, selectedPass, follow, onFollowChange]);

  // A station asked for from the Ground Stations screen: face it and open its card, adjusting
  // state during render as React documents. It replaces the first turn to the spacecraft.
  const requestedStation =
    stationToShow === null ? undefined : stations.find((station) => station.id === stationToShow);
  const [shownRequestId, setShownRequestId] = useState<string | null>(null);
  if (requestedStation && requestedStation.id !== shownRequestId) {
    setShownRequestId(requestedStation.id);
    setFramedSpacecraft(true);
    setView((current) => ({
      ...current,
      centreLongitude: requestedStation.location.longitude_deg,
      centreLatitude: requestedStation.location.latitude_deg,
    }));
    setOpenStationId(requestedStation.id);
  }
  // Turning to a station stops following, as a drag does.
  useEffect(() => {
    if (shownRequestId === null || stationToShow !== shownRequestId) return;
    if (follow) onFollowChange(false);
    onStationShown();
  }, [shownRequestId, stationToShow, follow, onFollowChange, onStationShown]);

  // An Image asked for from S15: face its footprint, the same way as a station.
  const [shownImage, setShownImage] = useState<number | null>(null);
  if (imageToShow !== null && imageToShow.number !== shownImage) {
    setShownImage(imageToShow.number);
    setFramedSpacecraft(true);
    setView((current) => ({
      ...current,
      centreLongitude: imageToShow.centre[0],
      centreLatitude: imageToShow.centre[1],
    }));
  }
  useEffect(() => {
    if (shownImage === null || imageToShow?.number !== shownImage) return;
    if (follow) onFollowChange(false);
    onImageShown();
  }, [shownImage, imageToShow, follow, onFollowChange, onImageShown]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const observer = new ResizeObserver(([entry]) => {
      setSize({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const canvas = starsRef.current;
    if (!canvas || size.width === 0) return;
    const context = sharpCanvas(canvas, size.width, size.height);
    if (context) drawStars(context, size.width, size.height);
  }, [size]);

  useEffect(() => {
    const canvas = globeRef.current;
    if (!canvas || size.width === 0) return;
    const context = sharpCanvas(canvas, size.width, size.height);
    if (!context) return;
    const globeView = globeViewFor(size, {
      centreLongitude: shownView.centreLongitude,
      centreLatitude: shownView.centreLatitude,
      zoom: shownView.zoom,
    });
    const spacecraft = state && {
      name: active.name,
      colour: SPACECRAFT_COLOURS[active.colour],
      longitudeDeg: state.longitude_deg,
      latitudeDeg: state.latitude_deg,
      altitudeKm: state.altitude_km,
      footprintRadiusDeg: state.footprint_radius_deg,
      stale,
    };
    const scene = {
      spacecraft,
      others,
      track,
      ring,
      stale,
      sun,
      stations,
      stationStatuses,
      layers,
      contacts,
      selectedPass,
      footprints,
      plannedCaptures,
    };
    drawGlobe(context, size, globeView, scene);
  }, [
    size,
    shownView.centreLongitude,
    shownView.centreLatitude,
    shownView.zoom,
    active,
    others,
    state,
    stale,
    sun,
    track,
    ring,
    stations,
    stationStatuses,
    layers,
    contacts,
    selectedPass,
    footprints,
    plannedCaptures,
  ]);

  useEffect(() => {
    const canvas = globeRef.current;
    if (!canvas) return;
    // A passive listener can't stop the page from scrolling, so this one is attached by hand.
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      setView((current) => ({
        ...current,
        zoom: clamp(current.zoom * (event.deltaY < 0 ? 1.08 : 0.93), MIN_ZOOM, MAX_ZOOM),
      }));
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onWheel);
  }, []);

  const startDrag = (event: React.PointerEvent<HTMLCanvasElement>) => {
    // Turning the globe by hand ends Follow; otherwise the next position would turn it back.
    if (follow) onFollowChange(false);
    setView(shownView);
    dragRef.current = { x: event.clientX, y: event.clientY, start: shownView };
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const moveDrag = (event: React.PointerEvent<HTMLCanvasElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const degreesPerPixel = DRAG_DEGREES_PER_PIXEL / drag.start.zoom;
    setView({
      ...drag.start,
      centreLongitude: drag.start.centreLongitude - (event.clientX - drag.x) * degreesPerPixel,
      centreLatitude: clamp(
        drag.start.centreLatitude + (event.clientY - drag.y) * degreesPerPixel,
        -85,
        85,
      ),
    });
  };
  const endDrag = () => {
    dragRef.current = null;
  };

  const zoomBy = (factor: number) =>
    setView((current) => ({ ...current, zoom: clamp(current.zoom * factor, MIN_ZOOM, MAX_ZOOM) }));
  const resetView = () => {
    setView({ ...shownView, zoom: 1 });
    if (state) onFollowChange(true);
  };

  const closeStationCard = useCallback(() => {
    setOpenStationId((openId) => {
      if (openId) stationButtonsRef.current.get(openId)?.focus();
      return null;
    });
  }, []);

  // Each visible station gets a real button over its dot, so a keyboard can reach it too.
  const globeView = globeViewFor(size, shownView);
  const shownStations =
    layers.groundStations && size.width > 0
      ? stations.flatMap((station) => {
          const point = projectAboveEarth(
            station.location.longitude_deg,
            station.location.latitude_deg,
            1,
            globeView,
          );
          return stationIsShown(point.facing) ? [{ station, x: point.x, y: point.y }] : [];
        })
      : [];
  // Stations a few km apart share a dot on screen. The later one's button sits on its name
  // instead, which the globe draws a line lower, so a pointer can still reach each station.
  const stationButtons = shownStations.map((shown, index) => ({
    ...shown,
    onName: shownStations
      .slice(0, index)
      .some((earlier) => Math.hypot(earlier.x - shown.x, earlier.y - shown.y) < STATION_BUTTON_PX),
  }));
  const openStation = shownStations.find(({ station }) => station.id === openStationId);

  const description = state
    ? `Globe with ${active.name} over ${formatLatitude(state.latitude_deg)}, ${formatLongitude(state.longitude_deg)}`
    : `Globe; ${active.name}'s position is not known yet`;

  // A real button over each other spacecraft, so a keyboard can reach it too.
  const otherButtons =
    size.width > 0
      ? others.flatMap(({ noradId, spacecraft }) => {
          const point = projectAboveEarth(
            spacecraft.longitudeDeg,
            spacecraft.latitudeDeg,
            (EARTH_RADIUS_KM + spacecraft.altitudeKm) / EARTH_RADIUS_KM,
            globeView,
          );
          return point.visible ? [{ noradId, name: spacecraft.name, x: point.x, y: point.y }] : [];
        })
      : [];

  return (
    <div ref={containerRef} className="globe">
      <canvas ref={starsRef} className="globe-layer" aria-hidden="true" />
      <canvas
        ref={globeRef}
        className="globe-layer globe-surface"
        role="img"
        aria-label={description}
        onPointerDown={startDrag}
        onPointerMove={moveDrag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      />
      {stationButtons.map(({ station, x, y, onName }) => (
        <button
          key={station.id}
          ref={(button) => {
            if (button) stationButtonsRef.current.set(station.id, button);
            else stationButtonsRef.current.delete(station.id);
          }}
          type="button"
          className={onName ? "station-button on-name" : "station-button"}
          aria-label={`${station.name} ground station`}
          aria-expanded={station.id === openStationId}
          style={
            onName
              ? { left: x + 7, top: y + 7, width: station.name.length * 7 + 4 }
              : { left: x, top: y }
          }
          onClick={() => setOpenStationId(station.id)}
        />
      ))}
      {otherButtons.map(({ noradId, name, x, y }) => (
        <button
          key={noradId}
          type="button"
          className="spacecraft-button"
          aria-label={`Work with ${name}`}
          title={`Work with ${name}`}
          style={{ left: x, top: y }}
          onPointerEnter={() => onPointAt(noradId)}
          onPointerLeave={() => onPointAt(null)}
          onFocus={() => onPointAt(noradId)}
          onBlur={() => onPointAt(null)}
          onClick={() => onActivate(noradId)}
        />
      ))}
      {openStation && (
        <StationCard
          station={openStation.station}
          x={openStation.x}
          y={openStation.y}
          status={stationStatuses.get(openStation.station.id) ?? "unknown"}
          statusLine={stationStatusLine(openStation.station.id)}
          nextPass={stationNextPass(openStation.station.id)}
          onClose={closeStationCard}
          onOpenGroundStations={onOpenGroundStations}
        />
      )}
      <div className="surface globe-controls">
        <button type="button" aria-label="Zoom in" title="Zoom in" onClick={() => zoomBy(1.15)}>
          +
        </button>
        <button
          type="button"
          aria-label="Zoom out"
          title="Zoom out"
          onClick={() => zoomBy(1 / 1.15)}
        >
          −
        </button>
        <button type="button" aria-label="Reset view" title="Reset view" onClick={resetView}>
          ⟲
        </button>
        {state && (
          <button
            type="button"
            className="follow"
            aria-label="Follow"
            aria-pressed={follow}
            title="Follow: keep the spacecraft in the centre"
            onClick={() => onFollowChange(!follow)}
          >
            {/* A crosshair, so Follow is as square as the controls above it. */}
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <circle cx="8" cy="8" r="4.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
              <circle cx="8" cy="8" r="1.25" fill="currentColor" />
              <path
                d="M8 1v2.5M8 12.5V15M1 8h2.5M12.5 8H15"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
              />
            </svg>
          </button>
        )}
      </div>
    </div>
  );
}
