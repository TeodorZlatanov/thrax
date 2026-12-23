import { type PointerEvent, useEffect, useId, useMemo, useState } from "react";

import { Select } from "../controls/Select";
import { type ArchivedSeries, fetchSeries, parameterPageUrl } from "../telemetry/archivedSeries";
import { plotModel, runPath } from "../telemetry/plotModel";
import { PlotAxes } from "../telemetry/TelemetryPlot";
import { useWidth } from "../telemetry/useWidth";
import { parameterInfo, parameterOptionsFor } from "./replayParameters";
import { bandAt, decimate, dragInterval, runsByMedian } from "./replayView";
import { REPLAY_ARCHIVES, type ReplayKind } from "./replayApi";
import "../telemetry/Telemetry.css";
import { askThrax } from "../session/askThrax";

const PLOT_HEIGHT_PX = 120;
/** Above this many samples a plot shows its line alone: a dot each would bury it. */
const MOST_DOTS = 1500;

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
  /** The marks to draw as bands, on an ESA week; none on CatSat. */
  marks?: readonly { key: string; startMs: number; endMs: number }[];
  /** ESA's labels once the week is revealed, drawn in a lane of their own at the plot's foot. */
  labels?: readonly PlotLabel[];
  /** Called with the interval dragged across the plot; absent where nothing can be marked. */
  onMarked?: (interval: { startMs: number; endMs: number }) => void;
};

/** A revealed label as a plot draws it. */
export type PlotLabel = {
  key: string;
  startMs: number;
  endMs: number;
  category: "Anomaly" | "Rare Event" | "Communication Gap";
};

const LABEL_LANE_PX = 8;
const CATEGORY_CLASS = { Anomaly: "anomaly", "Rare Event": "rare", "Communication Gap": "gap" };

type Read = { key: string; series: ArchivedSeries | null; failed: boolean };

async function getJson(url: string): Promise<unknown> {
  const response = await askThrax(url);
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
  marks = [],
  labels = [],
  onMarked,
}: ReplayPlotProps) {
  const [dragFrom, setDragFrom] = useState<{ fromX: number; toX: number } | null>(null);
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
  const series = current?.series ?? null;
  // Built once a series and size, not every second the playhead moves: only its clip does.
  const model = useMemo(() => {
    if (!series || width === 0) return null;
    // An ESA channel is split at its own gaps first, then each run thinned to the plot's width.
    const runs = kind === "esa" ? runsByMedian(series.samples) : null;
    const thinned =
      runs === null
        ? null
        : runs.map((run) => decimate(run, startMs, endMs, width)).filter((run) => run.length);
    return plotModel({
      samples: thinned === null ? [...series.samples] : thinned.flat(),
      runStarts: thinned === null ? undefined : new Set(thinned.map((run) => run[0].timeMs)),
      startMs,
      endMs,
      width,
      height: PLOT_HEIGHT_PX,
      states: series.states,
    });
  }, [series, width, startMs, endMs, kind]);
  const lines = useMemo(
    () => model?.runs.map((run) => <path key={run[0].timeMs} d={runPath(run)} />) ?? [],
    [model],
  );
  const dotted = (series?.samples.length ?? 0) <= MOST_DOTS;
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
          <p className="plot-message">
            No {info.label.toLowerCase()} in this {kind === "catsat" ? "stretch" : "week"}.
          </p>
        ) : (
          model !== null && (
            <svg
              className={`plot${onMarked ? " replay-markable" : ""}`}
              onPointerDown={(event: PointerEvent<SVGSVGElement>) => {
                if (!onMarked) return;
                event.currentTarget.setPointerCapture(event.pointerId);
                const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
                setDragFrom({ fromX: x, toX: x });
              }}
              onPointerMove={(event: PointerEvent<SVGSVGElement>) => {
                if (dragFrom === null) return;
                const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
                setDragFrom({ ...dragFrom, toX: x });
              }}
              onPointerUp={() => {
                if (dragFrom === null || model === null) return;
                const interval = dragInterval(
                  dragFrom.fromX,
                  dragFrom.toX,
                  model.area,
                  startMs,
                  endMs,
                );
                setDragFrom(null);
                if (interval !== null) onMarked?.(interval);
              }}
              onPointerCancel={() => setDragFrom(null)}
              width={width}
              height={PLOT_HEIGHT_PX}
              role="img"
              aria-label={`${title} over the ${kind === "catsat" ? "stretch" : "week"}: ${current.series?.samples.length} samples`}
            >
              <PlotAxes model={model} />
              <g className="replay-labels">
                {labels.map((each) => {
                  const band = bandAt(each, model.area, startMs, endMs);
                  return (
                    band && (
                      <rect
                        key={each.key}
                        className={CATEGORY_CLASS[each.category]}
                        x={band.x}
                        width={band.width}
                        y={model.area.bottom - LABEL_LANE_PX}
                        height={LABEL_LANE_PX}
                      >
                        <title>{each.category}</title>
                      </rect>
                    )
                  );
                })}
              </g>
              <g className="replay-marks">
                {marks.map((each) => {
                  const band = bandAt(each, model.area, startMs, endMs);
                  return (
                    band && (
                      <rect
                        key={each.key}
                        x={band.x}
                        width={band.width}
                        y={model.area.top}
                        height={model.area.bottom - model.area.top}
                      />
                    )
                  );
                })}
                {dragFrom !== null && (
                  <rect
                    className="replay-mark-draft"
                    x={Math.min(dragFrom.fromX, dragFrom.toX)}
                    width={Math.abs(dragFrom.toX - dragFrom.fromX)}
                    y={model.area.top}
                    height={model.area.bottom - model.area.top}
                  />
                )}
              </g>
              {(() => {
                const area = model.area;
                const x =
                  playheadMs === null
                    ? area.right
                    : area.left +
                      ((Math.min(Math.max(playheadMs, startMs), endMs) - startMs) /
                        Math.max(1, endMs - startMs)) *
                        (area.right - area.left);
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
                    {dotted && (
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
                    )}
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
