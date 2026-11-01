import { useEffect, useState } from "react";

import { Select } from "../controls/Select";
import { type ArchivedSeries, fetchSeries, parameterPageUrl } from "../telemetry/archivedSeries";
import { plotModel, runPath } from "../telemetry/plotModel";
import { PlotAxes } from "../telemetry/TelemetryPlot";
import { useWidth } from "../telemetry/useWidth";
import { catsatParameter, parameterOptions } from "./catsatParameters";
import { REPLAY_INSTANCE } from "./replayApi";
import "../telemetry/Telemetry.css";

const PLOT_HEIGHT_PX = 120;
const OPTIONS = parameterOptions();

type ReplayPlotProps = {
  parameter: string;
  onParameterChange: (name: string) => void;
  startMs: number;
  endMs: number;
  /** Changes when a stretch is opened again, so the plot reads the archive afresh. */
  readKey: string;
};

type Read = { key: string; series: ArchivedSeries | null; failed: boolean };

async function getJson(url: string): Promise<unknown> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Yamcs answered ${response.status}`);
  return response.json();
}

/**
 * One of S16's plots: a CatSat parameter over the whole open stretch, from thrax-replay's archive.
 * CatSat is heard minutes apart, so each sample is marked as well as joined to its neighbours.
 */
export function ReplayPlot({
  parameter,
  onParameterChange,
  startMs,
  endMs,
  readKey,
}: ReplayPlotProps) {
  const [areaRef, width] = useWidth<HTMLDivElement>();
  const info = catsatParameter(parameter);
  const request = `${readKey}|${parameter}|${startMs}|${endMs}`;
  const [read, setRead] = useState<Read | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchSeries(
      parameter,
      (next) => parameterPageUrl(REPLAY_INSTANCE, "CATSAT", parameter, startMs, endMs, next),
      getJson,
    )
      .then((series) => !cancelled && setRead({ key: request, series, failed: false }))
      .catch(() => !cancelled && setRead({ key: request, series: null, failed: true }));
    return () => {
      cancelled = true;
    };
  }, [request, parameter, startMs, endMs]);

  const current = read?.key === request ? read : null;
  const model =
    current?.series && width > 0
      ? plotModel({
          samples: current.series.samples,
          startMs,
          endMs,
          width,
          height: PLOT_HEIGHT_PX,
          states: current.series.states,
        })
      : null;
  const title = info.unit ? `${info.label} (${info.unit})` : info.label;

  return (
    <div className="replay-plot">
      <div className="replay-plot-head">
        <span className="replay-plot-title">{title}</span>
        <Select
          label={`Parameter for the ${info.label} plot`}
          labelDisplay="hidden"
          value={parameter}
          options={OPTIONS}
          onChange={onParameterChange}
        />
      </div>
      <div className="plot-area" ref={areaRef}>
        {current === null ? (
          <div className="plot-skeleton replay-plot-skeleton" role="status" aria-label="Loading" />
        ) : current.failed ? (
          <p className="plot-message plot-error" role="alert">
            Yamcs isn&apos;t answering. Retrying when the stretch opens again.
          </p>
        ) : current.series?.samples.length === 0 ? (
          <p className="plot-message">No {info.label.toLowerCase()} in this stretch.</p>
        ) : (
          model !== null && (
            <svg
              className="plot"
              width={width}
              height={PLOT_HEIGHT_PX}
              role="img"
              aria-label={`${title} over the stretch: ${current.series?.samples.length} samples`}
            >
              <PlotAxes model={model} />
              <g className="plot-line">
                {model.runs.map((run) => (
                  <path key={run[0].timeMs} d={runPath(run)} />
                ))}
              </g>
              <g className="replay-plot-dots">
                {model.samples.map((sample) => (
                  <circle key={sample.timeMs} cx={sample.x} cy={sample.y} r={2} />
                ))}
              </g>
            </svg>
          )
        )}
      </div>
    </div>
  );
}
