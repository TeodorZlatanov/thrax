import { SpacecraftName } from "../mission/SpacecraftName";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { SpacecraftState } from "./flightDynamicsApi";
import { formatAltitude, formatLatitude, formatLongitude, formatSpeed } from "./formatPosition";
import { formatLookAhead } from "./lookAhead";

type OrbitCardProps = { state: SpacecraftState; stale: boolean };

function statusLine(state: SpacecraftState, stale: boolean): string {
  if (stale) return "Stale: Flight Dynamics isn't responding. Retrying.";
  if (state.offset_s > 0) return `Preview at ${formatLookAhead(Math.round(state.offset_s / 60))}`;
  if (state.clock_source === "fallback")
    return "At Flight Dynamics' own UTC: Sim Clock not answering";
  return "At Sim Clock time";
}

/** The mock's orbit card, bottom left: the Active spacecraft's exact position and speed. */
export function OrbitCard({ state, stale }: OrbitCardProps) {
  const { spacecraft } = useMissionAddresses();
  const values: [string, string][] = [
    ["LAT", formatLatitude(state.latitude_deg)],
    ["LON", formatLongitude(state.longitude_deg)],
    ["ALT", formatAltitude(state.altitude_km)],
    ["VELOCITY", formatSpeed(state.speed_km_per_s)],
    ["LIGHT", state.sunlit ? "Sunlit" : "Eclipse"],
  ];
  return (
    <section
      className={`glass orbit-card${stale ? " stale" : ""}`}
      aria-label={`${spacecraft.name} position`}
    >
      <SpacecraftName spacecraft={spacecraft} />
      <dl>
        {values.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd className="mono">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="orbit-card-status">{statusLine(state, stale)}</p>
    </section>
  );
}
