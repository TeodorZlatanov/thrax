import { useEffect, useId, useState } from "react";

import { Select } from "../controls/Select";
import { type ArchivedSeries, fetchSeries, parameterPageUrl } from "../telemetry/archivedSeries";
import { plotModel, runPath } from "../telemetry/plotModel";
import { PlotAxes } from "../telemetry/TelemetryPlot";
import { useWidth } from "../telemetry/useWidth";
import { parameterInfo, parameterOptionsFor } from "./replayParameters";
import { REPLAY_ARCHIVES, type ReplayKind } from "./replayApi";
import "../telemetry/Telemetry.css";

const PLOT_HEIGHT_PX = 120;

type ReplayPlotProps = {
  /** Which Replay's archive the plot reads. */
  kind: ReplayKind;
  parameter: string;
  onParameterChange: (name: string) => void;
  startMs: number;
  endMs: number;
  /** Changes when a stretch is opened again, so the plot reads the archive afresh. */
  readKey: string;
  /** The playhead's onboard time; the plot is faint past it. Null while nothing plays. */
  playheadMs: number | null;
};

type Read = { key: string; series: ArchivedSeries | null; failed: boolean };

async function getJson(url: string): Promise<unknown> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Yamcs answered ${response.status}`);
  return response.json();
}

/**
 * One of S16's plots: a parameter over the whole open Replay, from its instance's archive.
 * CatSat is heard minutes apart, so each sample is marked as well as joined to its neighbours.
 */
export function ReplayPlot({
  kind,
  parameter,
  onParameterChange,
  startMs,
  endMs,
  readKey,
  playheadMs,
}: ReplayPlotProps) {
  const clipId = useId();
  const [areaRef, width] = useWidth<HTMLDivElement>();
  const info = parameterInfo(kind, parameter);
  const request = `${readKey}|${kind}|${parameter}|${startMs}|${endMs}`;
  const [read, setRead] = useState<Read | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchSeries(
      parameter,
      (next) =>
        parameterPageUrl(
          REPLAY_ARCHIVES[kind].instance,
          REPLAY_ARCHIVES[kind].spaceSystem,
          parameter,
          startMs,
          endMs,
          next,
          REPLAY_ARCHIVES[kind].source,
        ),
      getJson,
    )
      .then((series) => !cancelled && setRead({ key: request, series, failed: false }))
      .catch(() => !cancelled && setRead({ key: request, series: null, failed: true }));
    return () => {
      cancelled = true;
    };
  }, [request, kind, parameter, startMs, endMs]);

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
          options={parameterOptionsFor(kind)}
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
              {(() => {
                const area = model.area;
                const x =
                  playheadMs === null
                    ? area.right
                    : area.left +
                      ((Math.min(Math.max(playheadMs, startMs), endMs) - startMs) /
                        Math.max(1, endMs - startMs)) *
                        (area.right - area.left);
                const lines = model.runs.map((run) => (
                  <path key={run[0].timeMs} d={runPath(run)} />
                ));
                return (
                  <>
                    <clipPath id={`${clipId}-played`}>
                      <rect x={0} y={0} width={x} height={PLOT_HEIGHT_PX} />
                    </clipPath>
                    <clipPath id={`${clipId}-ahead`}>
                      <rect x={x} y={0} width={Math.max(0, width - x)} height={PLOT_HEIGHT_PX} />
                    </clipPath>
                    <g className="plot-line" clipPath={`url(#${clipId}-played)`}>
                      {lines}
                    </g>
                    <g className="plot-line replay-ahead" clipPath={`url(#${clipId}-ahead)`}>
                      {lines}
                    </g>
                    <g className="replay-plot-dots">
                      {model.samples.map((sample) => (
                        <circle
                          key={sample.timeMs}
                          className={
                            playheadMs !== null && sample.timeMs > playheadMs
                              ? "replay-ahead"
                              : undefined
                          }
                          cx={sample.x}
                          cy={sample.y}
                          r={2}
                        />
                      ))}
                    </g>
                    {playheadMs !== null && (
                      <line
                        className="replay-plot-playhead"
                        x1={x}
                        x2={x}
                        y1={area.top}
                        y2={area.bottom}
                      />
                    )}
                  </>
                );
              })()}
            </svg>
          )
        )}
      </div>
    </div>
  );
}
