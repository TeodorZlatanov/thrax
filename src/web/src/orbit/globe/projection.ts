const RADIANS = Math.PI / 180;

/** Where the globe sits on the canvas and which point of the Earth faces the viewer. */
export type GlobeView = {
  centreX: number;
  centreY: number;
  /** The Earth's radius on screen, in CSS pixels. */
  radius: number;
  centreLongitude: number;
  centreLatitude: number;
};

/**
 * A point projected onto the canvas, and whether the viewer can see it. `facing` runs from 1 at
 * the centre of the disc to 0 on the limb and below 0 on the far side.
 */
export type ScreenPoint = { x: number; y: number; visible: boolean; facing: number };

/**
 * Project a point at `radiusRatio` Earth radii from the centre (1 is the surface) with the
 * orthographic projection d3 uses for the globe, so a spacecraft lines up with the land under it.
 * A point above the Earth stays visible past the limb until the Earth's disc hides it.
 */
export function projectAboveEarth(
  longitudeDeg: number,
  latitudeDeg: number,
  radiusRatio: number,
  view: GlobeView,
): ScreenPoint {
  const longitude = (longitudeDeg - view.centreLongitude) * RADIANS;
  const latitude = latitudeDeg * RADIANS;
  const centreLatitude = view.centreLatitude * RADIANS;
  const x = Math.cos(latitude) * Math.sin(longitude);
  const y =
    Math.cos(centreLatitude) * Math.sin(latitude) -
    Math.sin(centreLatitude) * Math.cos(latitude) * Math.cos(longitude);
  const towardsViewer =
    Math.sin(centreLatitude) * Math.sin(latitude) +
    Math.cos(centreLatitude) * Math.cos(latitude) * Math.cos(longitude);
  return {
    x: view.centreX + view.radius * radiusRatio * x,
    y: view.centreY - view.radius * radiusRatio * y,
    visible: towardsViewer > 0 || radiusRatio * Math.hypot(x, y) > 1,
    facing: towardsViewer,
  };
}
