import type { SkyPlotView } from "./groundStationsView";
import {
  SKY_PLOT_CENTRE,
  SKY_PLOT_HORIZON_RADIUS,
  SKY_PLOT_SIZE,
  skyPlotPathData,
  skyPlotPoint,
  skyPlotRingRadius,
} from "./skyPlot";

const RING_ELEVATIONS_DEG = [30, 60];
const TOP = SKY_PLOT_CENTRE - SKY_PLOT_HORIZON_RADIUS;
const BOTTOM = SKY_PLOT_CENTRE + SKY_PLOT_HORIZON_RADIUS;

/**
 * A station's sky seen from below, as the brief draws it: north at the top, the zenith at the
 * centre, with the pass's path across it and, during contact, the spacecraft.
 */
export function SkyPlot({ view }: { view: SkyPlotView }) {
  const spacecraft = view.kind === "pass" && view.spacecraft ? skyPlotPoint(view.spacecraft) : null;
  return (
    <svg
      className="sky-plot"
      viewBox={`0 0 ${SKY_PLOT_SIZE} ${SKY_PLOT_SIZE}`}
      role="img"
      aria-label={view.description}
    >
      <circle
        className="sky-plot-horizon"
        cx={SKY_PLOT_CENTRE}
        cy={SKY_PLOT_CENTRE}
        r={SKY_PLOT_HORIZON_RADIUS}
      />
      {RING_ELEVATIONS_DEG.map((elevation) => (
        <circle
          key={elevation}
          className="sky-plot-ring"
          cx={SKY_PLOT_CENTRE}
          cy={SKY_PLOT_CENTRE}
          r={skyPlotRingRadius(elevation)}
        />
      ))}
      <path
        className="sky-plot-cross"
        d={`M${SKY_PLOT_CENTRE} ${TOP}V${BOTTOM}M${TOP} ${SKY_PLOT_CENTRE}H${BOTTOM}`}
      />
      <text className="sky-plot-north" x={SKY_PLOT_CENTRE} y={6} textAnchor="middle">
        N
      </text>
      {view.kind === "pass" && view.path && (
        <path
          className={`sky-plot-path${view.inProgress ? "" : " faded"}`}
          d={skyPlotPathData(view.path)}
        />
      )}
      {spacecraft && (
        <circle className="sky-plot-spacecraft" cx={spacecraft.x} cy={spacecraft.y} r={2.6} />
      )}
    </svg>
  );
}
