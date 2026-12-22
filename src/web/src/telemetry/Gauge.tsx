import { LimitChip } from "./LimitChip";
import { gaugeFill } from "./telemetryView";
import type { TelemetryValue } from "./yamcsApi";

// The mock's arc: ±2.2 rad around the top, radius 58, centred at (100, 100).
const START = -2.2;
const END = 2.2;
const RADIUS = 58;

function point(angle: number, radius: number): [number, number] {
  return [100 + radius * Math.sin(angle), 100 - radius * Math.cos(angle)];
}

function arc(from: number, to: number): string {
  const [x0, y0] = point(from, RADIUS);
  const [x1, y1] = point(to, RADIUS);
  const large = to - from > Math.PI ? 1 : 0;
  return `M${x0} ${y0}A${RADIUS} ${RADIUS} 0 ${large} 1 ${x1} ${y1}`;
}

const TICKS = Array.from({ length: 11 }, (_, index) => {
  const angle = START + ((END - START) * index) / 10;
  const [x1, y1] = point(angle, 74);
  const [x2, y2] = point(angle, index % 5 ? 70 : 66);
  return { x1, y1, x2, y2 };
});

type GaugeProps = {
  label: string;
  unit: string;
  decimals: number;
  min: number;
  max: number;
  value: TelemetryValue | null;
  greyed: boolean;
};

/** The brief's arc gauge: one Telemetry parameter on its scale, coloured by its limits. */
export function Gauge({ label, unit, decimals, min, max, value, greyed }: GaugeProps) {
  const number = value !== null && typeof value.value === "number" ? value.value : null;
  const limit = value?.limit ?? "none";
  const tone = greyed ? "greyed" : limit === "warn" || limit === "alarm" ? limit : "ok";
  const fill = number === null ? 0 : gaugeFill(number, min, max);
  return (
    <figure className={`surface card gauge ${tone}`}>
      <svg viewBox="0 0 200 154" aria-hidden="true">
        {TICKS.map((tick, index) => (
          <line key={index} className="gauge-tick" {...tick} />
        ))}
        <path className="gauge-track" d={arc(START, END)} />
        {fill > 0 && <path className="gauge-fill" d={arc(START, START + (END - START) * fill)} />}
        <text x="100" y="100" className="gauge-value">
          {number === null ? "No data" : number.toFixed(decimals)}
        </text>
        {number !== null && (
          <text x="100" y="122" className="gauge-unit">
            {unit}
          </text>
        )}
      </svg>
      <figcaption>
        <span className="gauge-label">{label}</span>
        <span className="visually-hidden">
          {number === null ? "No data" : `${number.toFixed(decimals)} ${unit}`}
        </span>
        {(limit === "warn" || limit === "alarm") && <LimitChip limit={limit} greyed={greyed} />}
      </figcaption>
    </figure>
  );
}
