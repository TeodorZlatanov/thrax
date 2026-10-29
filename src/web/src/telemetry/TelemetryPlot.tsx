import { useEffect, useRef, useState } from "react";

import { Select } from "../controls/Select";
import { PARAMETERS, type ParameterInfo } from "./parameters";
import { plotModel, runPath, type PlotModel } from "./plotModel";
import type { PlotHistory } from "./usePlotHistory";

/** The plot's height inside its card, from the design brief. */
const PLOT_HEIGHT_PX = 240;

const PARAMETER_OPTIONS = PARAMETERS.map((parameter) => ({
  value: parameter.name,
  label: parameter.label,
}));

type TelemetryPlotProps = {
  parameter: ParameterInfo;
  onParameterChange: (name: string) => void;
  history: PlotHistory;
  /** "PLANA in 1:23:45" when no frame has ever arrived; the plot area says so instead. */
  noTelemetry: { nextAos: string | null } | null;
  onRetry: () => void;
  nowMs: number;
};

function cardLabel(parameter: ParameterInfo): string {
  return parameter.unit ? `${parameter.label} (${parameter.unit})` : parameter.label;
}

/** Tracks an element's width, so the plot's ticks and line are laid out in real pixels. */
function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** The axes behind the line; eclipse bands and limit lines go between these and the line. */
function PlotAxes({ model }: { model: PlotModel }) {
  const { area } = model;
  return (
    <g className="plot-axes">
      {model.valueTicks.map((tick) => (
        <g key={tick.label}>
          <line
            className="plot-gridline"
            x1={area.left}
            x2={area.right}
            y1={tick.at}
            y2={tick.at}
          />
          <text className="plot-tick" x={area.left - 8} y={tick.at} textAnchor="end" dy="0.35em">
            {tick.label}
          </text>
        </g>
      ))}
      {model.timeTicks.map((tick) => (
        <text
          key={tick.label}
          className="plot-tick"
          x={tick.at}
          y={area.bottom + 16}
          textAnchor="middle"
        >
          {tick.label}
        </text>
      ))}
    </g>
  );
}

function PlotLine({ model }: { model: PlotModel }) {
  return (
    <g className="plot-line">
      {model.runs.map((run) => (
        <path key={run[0]?.x} d={runPath(run)} />
      ))}
    </g>
  );
}

function PlotFailed({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="plot-message plot-error" role="alert">
      <svg className="plot-error-icon" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="10" />
        <path d="M12 8v4" />
        <path d="M12 16h.01" />
      </svg>
      <span>Couldn&apos;t load the last 24 hours from Yamcs.</span>
      <button type="button" className="button small" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}

/**
 * The plot card on Telemetry (S3): one Telemetry parameter over the last 24 hours, a gap wherever
 * no packet arrived for more than 5 s, which is between passes.
 */
export function TelemetryPlot({
  parameter,
  onParameterChange,
  history,
  noTelemetry,
  onRetry,
  nowMs,
}: TelemetryPlotProps) {
  const [areaRef, width] = useWidth<HTMLDivElement>();
  const model =
    history.kind === "loaded" && width > 0
      ? plotModel({
          samples: history.series.samples,
          states: history.series.states,
          endMs: nowMs,
          width,
          height: PLOT_HEIGHT_PX,
        })
      : null;

  let body: React.ReactNode;
  if (noTelemetry !== null) {
    body = (
      <p className="plot-message">
        No telemetry yet. The first frames arrive at the next AOS
        {noTelemetry.nextAos ? `: ${noTelemetry.nextAos}` : ""}.
      </p>
    );
  } else if (history.kind === "failed") {
    body = <PlotFailed onRetry={onRetry} />;
  } else if (history.kind === "loading") {
    body = <div className="plot-skeleton" aria-label="Loading the last 24 hours" role="status" />;
  } else if (model !== null) {
    body = (
      <svg
        className="plot"
        width={width}
        height={PLOT_HEIGHT_PX}
        role="img"
        aria-label={`${cardLabel(parameter)} over the last 24 hours`}
      >
        <PlotAxes model={model} />
        <PlotLine model={model} />
      </svg>
    );
  }

  return (
    <section className="glass card telemetry-plot" aria-labelledby="telemetry-plot-title">
      <div className="card-head">
        <h3 id="telemetry-plot-title">{cardLabel(parameter)} · last 24 hours</h3>
        <Select
          label="Parameter"
          value={parameter.name}
          options={PARAMETER_OPTIONS}
          onChange={onParameterChange}
        />
      </div>
      <div className="plot-area" ref={areaRef}>
        {body}
      </div>
    </section>
  );
}
