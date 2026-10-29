/** The sky plot's drawing units: a 100 × 100 view box with the horizon circle inside it. */
export const SKY_PLOT_SIZE = 100;
export const SKY_PLOT_CENTRE = SKY_PLOT_SIZE / 2;
/** The horizon's radius; the rest of the view box leaves room for the "N" above it. */
export const SKY_PLOT_HORIZON_RADIUS = 42;

/** A point in the sky plot's view box, y downwards. */
export type SkyPlotPoint = { x: number; y: number };

/** A direction in a station's sky, in degrees; azimuth clockwise from north. */
export type SkyDirection = { azimuth_deg: number; elevation_deg: number };

/**
 * Where a direction in the station's sky sits on the plot: north at the top, east to the right,
 * the zenith at the centre and the horizon on the edge, distance from the centre linear in
 * elevation. Elevations outside 0° to 90° are held to the edge or the centre.
 */
export function skyPlotPoint({ azimuth_deg, elevation_deg }: SkyDirection): SkyPlotPoint {
  const elevation = Math.min(90, Math.max(0, elevation_deg));
  const distance = (SKY_PLOT_HORIZON_RADIUS * (90 - elevation)) / 90;
  const azimuth = (azimuth_deg * Math.PI) / 180;
  return {
    x: SKY_PLOT_CENTRE + distance * Math.sin(azimuth),
    y: SKY_PLOT_CENTRE - distance * Math.cos(azimuth),
  };
}

/** The radius of the ring at an elevation, in view-box units. */
export function skyPlotRingRadius(elevationDeg: number): number {
  return SKY_PLOT_CENTRE - skyPlotPoint({ azimuth_deg: 0, elevation_deg: elevationDeg }).y;
}

/** An SVG path through the directions in order, or "" for none. */
export function skyPlotPathData(directions: readonly SkyDirection[]): string {
  return directions
    .map((direction, index) => {
      const { x, y } = skyPlotPoint(direction);
      return `${index === 0 ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join("");
}
