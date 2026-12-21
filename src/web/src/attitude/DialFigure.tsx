import type { Dial } from "./dials";

// The gauge's arc, ±2.2 rad around the top, on a smaller face.
const START = -2.2;
const END = 2.2;
const RADIUS = 46;

function arc(to: number): string {
  const point = (angle: number) =>
    `${60 + RADIUS * Math.sin(angle)} ${58 - RADIUS * Math.cos(angle)}`;
  const large = to - START > Math.PI ? 1 : 0;
  return `M${point(START)}A${RADIUS} ${RADIUS} 0 ${large} 1 ${point(to)}`;
}

/** One small dial over the scene; greyed when its value is expected and not measured. */
export function DialFigure({ dial }: { dial: Dial }) {
  const { name, value, unit, fill, expected } = dial;
  return (
    <figure className={expected ? "dial expected" : "dial"}>
      <svg viewBox="0 0 120 106" aria-hidden="true">
        <path className="dial-track" d={arc(END)} />
        {fill > 0.004 && <path className="dial-fill" d={arc(START + (END - START) * fill)} />}
        <text x="60" y="64" className="dial-value">
          {value}
        </text>
        <text x="60" y="81" className="dial-unit">
          {unit}
        </text>
      </svg>
      <figcaption>
        {name}
        <span className="visually-hidden">
          {value === "–" ? unit : `${value} ${unit}`}
          {expected && ", expected"}
        </span>
      </figcaption>
    </figure>
  );
}
