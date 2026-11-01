import { useEffect, useId, useState } from "react";

import { Select } from "../controls/Select";
import { PARAMETERS, type ParameterInfo } from "./parameters";
import {
  isPlotKey,
  nearestSampleIndex,
  plotModel,
  type PlotEclipse,
  type PlotLimit,
  type PlotModel,
  type PlotReadout,
  readoutAtSample,
  readoutAtX,
  runPath,
  stepSample,
} from "./plotModel";
import { formatUtcTime, formatValue } from "./telemetryView";
import type { PlotHistory } from "./usePlotHistory";
import { useWidth } from "./useWidth";
import { type PlotRange, rangeLabel } from "./plotRange";

/** The plot's height inside its card, from the design brief. */
const PLOT_HEIGHT_PX = 240;
/** The moon at the top of a wide eclipse band. */
const MOON_PX = 12;
/** A screen reader hears the readout once the keys pause, not at every sample passed. */
const ANNOUNCE_AFTER_MS = 500;
/** The readout box sits this far from the crosshair, on whichever side has room. */
const READOUT_OFFSET_PX = 12;

const PARAMETER_OPTIONS = PARAMETERS.map((parameter) => ({
  value: parameter.name,
  label: parameter.label,
}));

type TelemetryPlotProps = {
  parameter: ParameterInfo;
  onParameterChange: (name: string) => void;
  history: PlotHistory;
  limits: readonly PlotLimit[];
  eclipses: readonly PlotEclipse[];
  /** "PLANA in 1:23:45" when no frame has ever arrived; the plot area says so instead. */
  noTelemetry: { nextAos: string | null } | null;
  onRetry: () => void;
  nowMs: number;
  /** A saved Telemetry view's range, plotted instead of the last 24 hours; null for live. */
  range: PlotRange | null;
  onBackToLive: () => void;
};

function cardLabel(parameter: ParameterInfo): string {
  return parameter.unit ? `${parameter.label} (${parameter.unit})` : parameter.label;
}

/** The axes, behind everything else. */
export function PlotAxes({ model }: { model: PlotModel }) {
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
          key={tick.at}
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

/** Eclipse stretches as bands, the moon on each band wide enough for it. */
function PlotBands({ model }: { model: PlotModel }) {
  const { area } = model;
  return (
    <g className="plot-bands">
      {model.bands.map((band) => (
        <g key={band.left}>
          <rect
            className="plot-band"
            x={band.left}
            y={area.top}
            width={band.right - band.left}
            height={area.bottom - area.top}
          />
          {band.moon && (
            // Lucide's moon, at the brief's 1.75 px stroke.
            <svg
              className="plot-moon"
              x={(band.left + band.right) / 2 - MOON_PX / 2}
              y={area.top + 4}
              width={MOON_PX}
              height={MOON_PX}
              viewBox="0 0 24 24"
            >
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
          )}
        </g>
      ))}
    </g>
  );
}

function PlotLimits({ model }: { model: PlotModel }) {
  const { area } = model;
  return (
    <g className="plot-limits">
      {model.limits.map((limit) => (
        <g key={limit.label}>
          <line
            className={`plot-limit ${limit.level}`}
            x1={area.left}
            x2={area.right}
            y1={limit.y}
            y2={limit.y}
          />
          <text className="plot-limit-label" x={area.right} y={limit.y - 4} textAnchor="end">
            {limit.label}
          </text>
        </g>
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

/** The crosshair, and the dot on the line when the readout is on a sample. */
function PlotCrosshair({ model, readout }: { model: PlotModel; readout: PlotReadout }) {
  const { area } = model;
  return (
    <g className="plot-crosshair">
      <line x1={readout.x} x2={readout.x} y1={area.top} y2={area.bottom} />
      {readout.kind === "sample" && <circle cx={readout.x} cy={readout.y} r={3} />}
    </g>
  );
}

function readoutValue(readout: PlotReadout & { kind: "sample" }, parameter: ParameterInfo) {
  return formatValue(
    { value: readout.state ?? readout.value },
    parameter.decimals,
    parameter.unit,
    parameter.name,
  );
}

/** The readout as a sentence, for a screen reader. */
function readoutSentence(readout: PlotReadout, parameter: ParameterInfo): string {
  const time = formatUtcTime(readout.timeMs);
  if (readout.kind === "gap") return `${time}, no telemetry (between passes)`;
  return `${time}, ${readoutValue(readout, parameter)}, ${readout.sunlit ? "sunlit" : "eclipse"}`;
}

function ReadoutBox({
  readout,
  parameter,
  width,
}: {
  readout: PlotReadout;
  parameter: ParameterInfo;
  width: number;
}) {
  const onRight = readout.x < width / 2;
  const style = onRight
    ? { left: readout.x + READOUT_OFFSET_PX }
    : { right: width - readout.x + READOUT_OFFSET_PX };
  return (
    <div className="plot-readout" style={style} aria-hidden="true">
      <span className="mono">{formatUtcTime(readout.timeMs)}</span>
      {readout.kind === "sample" ? (
        <>
          <span className="mono plot-readout-value">{readoutValue(readout, parameter)}</span>
          <span className="muted">{readout.sunlit ? "Sunlit" : "Eclipse"}</span>
        </>
      ) : (
        <span className="muted">No telemetry (between passes)</span>
      )}
    </div>
  );
}

/** Where the readout is: under the pointer, or on a sample the keyboard chose, by its time. */
type ReadoutPlace = { kind: "pointer"; x: number } | { kind: "keyboard"; timeMs: number } | null;

function readoutAt(model: PlotModel, place: ReadoutPlace): PlotReadout | null {
  if (place === null) return null;
  if (place.kind === "pointer") return readoutAtX(model, place.x);
  return readoutAtSample(model, nearestSampleIndex(model, place.timeMs));
}

/**
 * The drawn plot, focusable: the pointer or Left, Right, Home and End move the readout, and a
 * screen reader hears it once the keys pause.
 */
function PlotDrawing({
  model,
  parameter,
  width,
  span,
}: {
  model: PlotModel;
  parameter: ParameterInfo;
  /** "the last 24 hours", or the chosen range in words. */
  span: string;
  width: number;
}) {
  const hintId = useId();
  const [place, setPlace] = useState<ReadoutPlace>(null);
  const [announcement, setAnnouncement] = useState("");
  const readout = readoutAt(model, place);
  const keyboardSentence =
    place?.kind === "keyboard" && readout !== null ? readoutSentence(readout, parameter) : "";

  useEffect(() => {
    if (keyboardSentence === "") return;
    const timer = setTimeout(() => setAnnouncement(keyboardSentence), ANNOUNCE_AFTER_MS);
    return () => clearTimeout(timer);
  }, [keyboardSentence]);

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (!isPlotKey(event.key)) return;
    event.preventDefault();
    const current = place?.kind === "keyboard" ? nearestSampleIndex(model, place.timeMs) : -1;
    const next = model.samples[stepSample(current, event.key, model.samples.length)];
    if (next !== undefined) setPlace({ kind: "keyboard", timeMs: next.timeMs });
  };

  return (
    <div
      className="plot-frame"
      role="group"
      tabIndex={0}
      aria-label={`${cardLabel(parameter)} over ${span}`}
      aria-describedby={hintId}
      onKeyDown={onKeyDown}
      onBlur={() => setPlace((current) => (current?.kind === "keyboard" ? null : current))}
    >
      <svg
        className="plot"
        width={width}
        height={PLOT_HEIGHT_PX}
        aria-hidden="true"
        onPointerMove={(event) =>
          setPlace({
            kind: "pointer",
            x: event.clientX - event.currentTarget.getBoundingClientRect().left,
          })
        }
        onPointerLeave={() => setPlace((current) => (current?.kind === "pointer" ? null : current))}
      >
        <PlotAxes model={model} />
        <PlotBands model={model} />
        <PlotLimits model={model} />
        <PlotLine model={model} />
        {readout && <PlotCrosshair model={model} readout={readout} />}
      </svg>
      {readout && <ReadoutBox readout={readout} parameter={parameter} width={width} />}
      <p id={hintId} className="visually-hidden">
        Left and Right arrows move one sample; Home and End go to the oldest and the newest.
      </p>
      <p className="visually-hidden" role="status">
        {announcement}
      </p>
    </div>
  );
}

function PlotFailed({ onRetry, span }: { onRetry: () => void; span: string }) {
  return (
    <div className="plot-message plot-error" role="alert">
      <svg className="plot-error-icon" viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="10" />
        <path d="M12 8v4" />
        <path d="M12 16h.01" />
      </svg>
      <span>Couldn&apos;t load {span} from Yamcs.</span>
      <button type="button" className="button small" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}

/**
 * The plot card on Telemetry (S3): one Telemetry parameter over the last 24 hours, or over a saved
 * view's range, a gap wherever no packet arrived for more than 5 s, which is between passes.
 */
export function TelemetryPlot({
  parameter,
  onParameterChange,
  history,
  limits,
  eclipses,
  noTelemetry,
  onRetry,
  nowMs,
  range,
  onBackToLive,
}: TelemetryPlotProps) {
  const [areaRef, width] = useWidth<HTMLDivElement>();
  const span = range ? rangeLabel(range) : "the last 24 hours";
  const model =
    history.kind === "loaded" && width > 0
      ? plotModel({
          samples: history.series.samples,
          states: history.series.states,
          eclipses,
          limits,
          unit: parameter.unit,
          ...(range ? { startMs: range.startMs, endMs: range.endMs } : { endMs: nowMs }),
          width,
          height: PLOT_HEIGHT_PX,
        })
      : null;

  let body: React.ReactNode;
  if (noTelemetry !== null && range === null) {
    body = (
      <p className="plot-message">
        No telemetry yet. The first frames arrive at the next AOS
        {noTelemetry.nextAos ? `: ${noTelemetry.nextAos}` : ""}.
      </p>
    );
  } else if (history.kind === "failed") {
    body = <PlotFailed onRetry={onRetry} span={span} />;
  } else if (history.kind === "loading") {
    body = <div className="plot-skeleton" aria-label={`Loading ${span}`} role="status" />;
  } else if (model !== null) {
    body = <PlotDrawing model={model} parameter={parameter} width={width} span={span} />;
  }

  return (
    <section className="glass card telemetry-plot" aria-labelledby="telemetry-plot-title">
      <div className="card-head">
        <h3 id="telemetry-plot-title">
          {cardLabel(parameter)} · {range ? rangeLabel(range) : "last 24 hours"}
        </h3>
        {range && (
          <button type="button" className="button small plot-back" onClick={onBackToLive}>
            Back to the last 24 hours
          </button>
        )}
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
