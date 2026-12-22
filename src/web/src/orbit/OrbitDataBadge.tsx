import type { CurrentElementSet, NoOrbitData } from "./flightDynamicsApi";
import { orbitDataBadge } from "./orbitDataBadge";

const LEVEL_LABELS = {
  nominal: "Nominal",
  warning: "Warning",
  alarm: "Alarm",
  inactive: "No data",
};

/** The orbit data badge, in the readout bottom left: which element set is in use and how far to trust it. */
export function OrbitDataBadge({ current }: { current: CurrentElementSet | NoOrbitData | null }) {
  if (!current) return null;
  const badge = orbitDataBadge(current);
  return (
    <section className={`orbit-data-badge level-${badge.level}`} aria-label="Orbit data">
      <span className="status-dot" aria-hidden="true" />
      <div>
        <span className="visually-hidden">{LEVEL_LABELS[badge.level]}: </span>
        {badge.lines.map((line) => (
          <p key={line.text} className={`badge-line tone-${line.tone}`}>
            {line.text}
          </p>
        ))}
      </div>
    </section>
  );
}
