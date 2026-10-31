import { useMemo } from "react";

import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import { useWidth } from "../telemetry/useWidth";
import {
  CONSUMED,
  GENERATED,
  parsePowerSamples,
  powerChartModel,
  powerSamplesUrl,
} from "./powerChart";

/** The chart's height inside its card. */
const CHART_HEIGHT_PX = 240;
// Dumped minutes arrive only during a pass, so the 24 hours change slowly.
const SAMPLES_POLL_MS = 60_000;
/** The moon at the top of a wide eclipse band, as on S3's plot. */
const MOON_PX = 12;

type PowerCardProps = {
  /** Flight Dynamics' eclipses of the last 24 hours. */
  pastEclipses: EclipsesAnswer | null;
  nowMs: number;
};

/**
 * The power card: solar input against bus load over the last 24 hours, generated in Accent with
 * a 20% fill and consumed in amber, eclipses shaded. Dumped minutes fill the time between passes;
 * a stretch with nothing archived is left as a gap.
 */
export function PowerCard({ pastEclipses, nowMs }: PowerCardProps) {
  const addresses = useMissionAddresses();
  const generatedPoll = usePoll(
    powerSamplesUrl(addresses, GENERATED, nowMs),
    SAMPLES_POLL_MS,
    parsePowerSamples,
  );
  const consumedPoll = usePoll(
    powerSamplesUrl(addresses, CONSUMED, nowMs),
    SAMPLES_POLL_MS,
    parsePowerSamples,
  );
  const [frameRef, width] = useWidth<HTMLDivElement>();
  const eclipses = useMemo(
    () =>
      pastEclipses?.kind === "eclipses"
        ? pastEclipses.eclipses.map((eclipse) => ({
            entryMs: Date.parse(eclipse.entry),
            exitMs: Date.parse(eclipse.exit),
          }))
        : [],
    [pastEclipses],
  );
  const loading = generatedPoll.latest === null || consumedPoll.latest === null;
  const stale = isLost(generatedPoll) || isLost(consumedPoll);
  const model =
    width > 0 && !loading
      ? powerChartModel({
          generated: generatedPoll.latest ?? [],
          consumed: consumedPoll.latest ?? [],
          eclipses,
          endMs: nowMs,
          width,
          height: CHART_HEIGHT_PX,
        })
      : null;

  return (
    <section
      className={`glass card overview-power span2${stale ? " greyed" : ""}`}
      aria-labelledby="overview-power-title"
    >
      <div className="card-head">
        <h3 id="overview-power-title">Power · 24 h</h3>
        <div className="power-legend" aria-hidden="true">
          <span>
            <i className="generated" />
            Generated
          </span>
          <span>
            <i className="consumed" />
            Consumed
          </span>
        </div>
      </div>
      <div ref={frameRef} className="power-chart">
        {loading && !stale && <span className="skeleton-chart" aria-hidden="true" />}
        {model && !model.hasData && (
          <p className="power-empty muted">Nothing archived in the last 24 hours</p>
        )}
        {model && model.hasData && (
          <svg
            className="plot"
            width={width}
            height={CHART_HEIGHT_PX}
            role="img"
            aria-label="Solar input generated against bus load consumed, in watts, over the last 24 hours, eclipses shaded"
          >
            <g className="plot-axes">
              {model.valueTicks.map((tick) => (
                <g key={tick.label}>
                  <line
                    className="plot-gridline"
                    x1={model.area.left}
                    x2={model.area.right}
                    y1={tick.at}
                    y2={tick.at}
                  />
                  <text
                    className="plot-tick"
                    x={model.area.left - 8}
                    y={tick.at}
                    textAnchor="end"
                    dy="0.35em"
                  >
                    {tick.label}
                  </text>
                </g>
              ))}
              {model.timeTicks.map((tick) => (
                <text
                  key={tick.label}
                  className="plot-tick"
                  x={tick.at}
                  y={model.area.bottom + 16}
                  textAnchor="middle"
                >
                  {tick.label}
                </text>
              ))}
            </g>
            <g className="plot-bands">
              {model.bands.map((band) => (
                <g key={band.left}>
                  <rect
                    className="plot-band"
                    x={band.left}
                    y={model.area.top}
                    width={band.right - band.left}
                    height={model.area.bottom - model.area.top}
                  />
                  {band.moon && (
                    // Lucide's moon, at the brief's 1.75 px stroke.
                    <svg
                      className="plot-moon"
                      x={(band.left + band.right) / 2 - MOON_PX / 2}
                      y={model.area.top + 4}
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
            <g className="power-generated">
              {model.generated.map((run) => (
                <g key={run.line}>
                  <path className="fill" d={run.fill} />
                  <path className="line" d={run.line} />
                </g>
              ))}
            </g>
            <g className="power-consumed">
              {model.consumed.map((run) => (
                <path key={run.line} className="line" d={run.line} />
              ))}
            </g>
          </svg>
        )}
      </div>
      {stale && <p className="overview-retrying">Yamcs isn&apos;t responding. Retrying.</p>}
    </section>
  );
}
