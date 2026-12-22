import { useEffect, useMemo, useRef, useState } from "react";

import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { type Contact, primeStationName } from "./contactApi";
import { Gauge } from "./Gauge";
import { LimitChip } from "./LimitChip";
import {
  formatOffset,
  newestHousekeepingUrl,
  type OnboardOffset,
  parseOnboardOffset,
} from "./onboardTime";
import { GAUGES, PARAMETERS, type ParameterGroup } from "./parameters";
import { rereadKey } from "./archivedSeries";
import { readPlotParameter, savePlotParameter } from "./plotParameter";
import { TelemetryPlot } from "./TelemetryPlot";
import {
  adcsModeTone,
  formatUtcTime,
  formatValue,
  heaterModeTone,
  heaterView,
  storeFill,
  modeView,
  telemetryView,
  type TelemetryView,
} from "./telemetryView";
import { useCurrentValues } from "./useCurrentValues";
import { useParameterLimits } from "./useParameterLimits";
import { usePlotHistory } from "./usePlotHistory";
import { type TelemetrySnapshot } from "./yamcsApi";
import type { PlotRange } from "./plotRange";
import "./Telemetry.css";

const OFFSET_POLL_MS = 5000;
const GROUPS: readonly ParameterGroup[] = [
  "Power",
  "Platform",
  "ADCS",
  "Thermal",
  "Payload",
  "Link",
];

type TelemetryProps = {
  passes: PassesAnswer | null;
  /** Flight Dynamics' eclipses over the last 24 hours, the plot's bands. */
  pastEclipses: EclipsesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  onOpenCommanding: () => void;
  /** A saved Telemetry view's range to open the plot on; null opens the last 24 hours. */
  initialRange: PlotRange | null;
};

function headlineFor(view: TelemetryView): string {
  switch (view.kind) {
    case "loading":
      return "Connecting to Yamcs";
    case "unreachable":
      return "Telemetry paused";
    case "no-telemetry":
      return "No telemetry yet";
    case "values":
      return view.headline;
  }
}

type LatestValuesProps = {
  view: TelemetryView;
  /** The onboard time offset the ground last measured; null before any Housekeeping. */
  offset: OnboardOffset | null;
  plotted: string;
  onPlot: (name: string) => void;
};

/** Every parameter's latest value, its rows scrolling in the card; a row chooses the plot. */
export function LatestValues({ view, offset, plotted, onPlot }: LatestValuesProps) {
  const values = view.kind === "values" ? view : null;
  const greyed = values === null || !values.receiving || values.paused;
  const plottedRow = useRef<HTMLTableRowElement>(null);
  // A parameter chosen in the plot's own dropdown can have its row out of sight.
  useEffect(() => {
    // In braces: newer browsers return a promise here, which React would call as a cleanup.
    plottedRow.current?.scrollIntoView({ block: "nearest" });
  }, [plotted]);
  return (
    <section className="surface card latest-values" aria-labelledby="latest-values-title">
      <div className="card-head">
        <h3 id="latest-values-title">Latest values</h3>
        {values && (
          <span className={`mono packet-time${values.late ? " late" : ""}`}>
            Packet {formatUtcTime(values.packetMs)}
          </span>
        )}
      </div>
      <div className="latest-values-rows">
        <table className={`telemetry-table${greyed ? " greyed" : ""}`}>
          {GROUPS.map((group) => (
            <tbody key={group}>
              <tr>
                <th scope="rowgroup" colSpan={3}>
                  {group}
                </th>
              </tr>
              {PARAMETERS.filter((parameter) => parameter.group === group).map((parameter) => {
                const value = values?.snapshot[parameter.name] ?? null;
                const isPlotted = parameter.name === plotted;
                return (
                  // The row is a larger target for the pointer; the button in it is the keyboard's.
                  <tr
                    key={parameter.name}
                    ref={isPlotted ? plottedRow : undefined}
                    className={isPlotted ? "plotted" : undefined}
                    onClick={() => onPlot(parameter.name)}
                  >
                    <th scope="row">
                      <button
                        type="button"
                        className="plot-choice"
                        aria-pressed={isPlotted}
                        aria-label={`Plot ${parameter.label} ${parameter.name}`}
                      >
                        {parameter.label}
                        <span className="mono parameter-name">{parameter.name}</span>
                      </button>
                    </th>
                    <td className="mono value">
                      {view.kind === "loading" ? (
                        <span className="skeleton" />
                      ) : value === null ? (
                        <span className="muted">No data</span>
                      ) : parameter.name === "STORE_COUNT" && typeof value.value === "number" ? (
                        <StoreFill count={value.value} />
                      ) : parameter.name === "ADCS_MODE" && typeof value.value === "string" ? (
                        <span className={`chip ${adcsModeTone(value.value)}`}>{value.value}</span>
                      ) : parameter.name === "HEATER_STATE" && values ? (
                        <HeaterRow snapshot={values.snapshot} />
                      ) : (
                        formatValue(value, parameter.decimals, parameter.unit, parameter.name)
                      )}
                    </td>
                    <td className="limit">
                      {value && <LimitChip limit={value.limit} greyed={greyed} />}
                    </td>
                  </tr>
                );
              })}
              {group === "Platform" && (
                // Measured on the ground, not sent down, so it has no plot and no limits.
                <tr>
                  <th scope="row">
                    <span className="plain-row-label">Onboard time offset</span>
                  </th>
                  <td className="mono value">
                    {view.kind === "loading" ? (
                      <span className="skeleton" />
                    ) : offset === null ? (
                      <span className="muted">No data</span>
                    ) : (
                      formatOffset(offset.offsetS)
                    )}
                  </td>
                  <td className="limit" />
                </tr>
              )}
            </tbody>
          ))}
        </table>
      </div>
    </section>
  );
}

/** The heater's row: "On" or "Off", then its setting as a chip, AUTO blue and OFF amber. */
function HeaterRow({ snapshot }: { snapshot: TelemetrySnapshot }) {
  const heater = heaterView(snapshot);
  if (heater === null) return <span className="muted">No data</span>;
  return (
    <span className="heater-row">
      {heater.state}
      {heater.mode && <span className={`chip ${heaterModeTone(heater.mode)}`}>{heater.mode}</span>}
    </span>
  );
}

/** The Onboard store's fill: "62% · 4.3 days" over a Progress bar, with no status colour. */
function StoreFill({ count }: { count: number }) {
  const fill = storeFill(count);
  return (
    <span className="store-fill">
      {fill.text}
      <span className="progress-bar" aria-hidden="true">
        <i style={{ width: `${fill.fraction * 100}%` }} />
      </span>
    </span>
  );
}

/**
 * The Telemetry screen (S3): BALKAN-2-SIM's latest Housekeeping from Yamcs, and whether it is
 * arriving now. Values grey between passes, when no station can hear the spacecraft.
 */
export function Telemetry({
  passes,
  pastEclipses,
  stations,
  contact,
  nowMs,
  onOpenCommanding,
  initialRange,
}: TelemetryProps) {
  const addresses = useMissionAddresses();
  const current = useCurrentValues();
  const offsetPoll = usePoll(newestHousekeepingUrl(addresses), OFFSET_POLL_MS, parseOnboardOffset);
  const stationNames = useMemo(
    () => new Map(stations.map((station) => [station.id, station.name])),
    [stations],
  );
  const view = telemetryView({
    snapshot: current.snapshot,
    yamcsLost: current.lost,
    contact: contact.latest,
    contactLost: isLost(contact),
    passes: passes?.kind === "passes" ? passes.passes : [],
    stationNames,
    nowMs,
  });
  const values = view.kind === "values" ? view : null;
  const mode = modeView(values?.snapshot ?? null);
  const greyed = values === null || !values.receiving || values.paused;
  const paused = view.kind === "unreachable" || (values?.paused ?? false);
  const [plotted, setPlotted] = useState(readPlotParameter);
  const [archiveAttempt, setArchiveAttempt] = useState(0);
  const [range, setRange] = useState(initialRange);
  const history = usePlotHistory(
    plotted,
    archiveAttempt,
    rereadKey(
      contact.latest !== null && primeStationName(contact.latest) !== null,
      nowMs,
      current.restarts,
    ),
    current.live?.[plotted],
    nowMs,
    range,
  );
  const limits = useParameterLimits(plotted, archiveAttempt);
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
  const plottedParameter =
    PARAMETERS.find((parameter) => parameter.name === plotted) ?? PARAMETERS[0];
  const plot = (name: string) => {
    setPlotted(name);
    savePlotParameter(name);
  };

  return (
    <section className="screen telemetry" aria-labelledby="telemetry-title">
      <header className="screen-head">
        <div>
          <div className="title-row">
            <h1 id="telemetry-title">Telemetry</h1>
            {mode && (
              <span className={mode.mode === "SAFE" ? "chip warning" : "chip nominal"}>
                {mode.mode}
              </span>
            )}
            {mode?.mode === "SAFE" && <span className="safe-mode-line">{mode.line}</span>}
          </div>
          <p className={values?.receiving ? "screen-line receiving" : "screen-line"}>
            {values?.receiving && <span className="status-dot nominal" aria-hidden="true" />}
            <span>
              {headlineFor(view)}
              {values?.transmitterOff && (
                <>
                  {" Send TX ON from "}
                  <a
                    className="text-link"
                    href="/commanding"
                    onClick={(event) => {
                      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) {
                        return;
                      }
                      event.preventDefault();
                      onOpenCommanding();
                    }}
                  >
                    Commanding
                  </a>
                  .
                </>
              )}
            </span>
          </p>
        </div>
        <div className="actions">
          <a className="button" href="/yamcs/" target="_blank" rel="noopener noreferrer">
            Open in Yamcs
          </a>
          <NotesButton screen="telemetry" className="screen-notes-button" />
        </div>
      </header>
      {paused && (
        <p className="telemetry-paused" role="status">
          Telemetry paused: Yamcs isn&apos;t responding. Retrying.
        </p>
      )}
      <div className="telemetry-layout">
        <div className="grid gauges">
          {GAUGES.map((gauge) => (
            <Gauge
              key={gauge.name}
              label={gauge.label}
              unit={gauge.unit}
              decimals={gauge.decimals}
              min={gauge.min}
              max={gauge.max}
              value={values?.snapshot[gauge.name] ?? null}
              greyed={greyed}
            />
          ))}
        </div>
        <TelemetryPlot
          parameter={plottedParameter}
          onParameterChange={plot}
          history={history}
          limits={limits}
          eclipses={eclipses}
          noTelemetry={view.kind === "no-telemetry" ? { nextAos: view.nextAos } : null}
          onRetry={() => setArchiveAttempt((attempt) => attempt + 1)}
          nowMs={nowMs}
          range={range}
          onBackToLive={() => setRange(null)}
        />
        <LatestValues view={view} offset={offsetPoll.latest} plotted={plotted} onPlot={plot} />
      </div>
    </section>
  );
}
