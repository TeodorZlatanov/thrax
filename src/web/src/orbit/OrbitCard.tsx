import { SpacecraftName } from "../mission/SpacecraftName";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { SpacecraftState } from "./flightDynamicsApi";
import { formatAltitude, formatLatitude, formatLongitude, formatSpeed } from "./formatPosition";
import { formatLookAhead } from "./lookAhead";

type OrbitCardProps = { state: SpacecraftState; stale: boolean };

/** What the Operator must know about the figures; null while they are simply live. */
function statusLine(state: SpacecraftState, stale: boolean): string | null {
  if (stale) return "Stale: Flight Dynamics isn't responding. Retrying.";
  if (state.offset_s > 0) return `Preview at ${formatLookAhead(Math.ceil(state.offset_s / 60))}`;
  if (state.clock_source === "fallback")
    return "At Flight Dynamics' own UTC: Sim Clock not answering";
  return null;
}

/** The Active spacecraft's exact position and speed, at the head of the readout, bottom left. */
export function OrbitCard({ state, stale }: OrbitCardProps) {
  const { spacecraft } = useMissionAddresses();
  const status = statusLine(state, stale);
  const values: [string, string][] = [
    ["Latitude", formatLatitude(state.latitude_deg)],
    ["Longitude", formatLongitude(state.longitude_deg)],
    ["Altitude", formatAltitude(state.altitude_km)],
    ["Speed", formatSpeed(state.speed_km_per_s)],
  ];
  // Live, the section below says it with its countdown; that one never follows a preview.
  if (state.offset_s > 0) values.push(["Light", state.sunlit ? "Sunlit" : "Eclipse"]);
  return (
    <section
      className={`orbit-card${stale ? " stale" : ""}`}
      aria-label={`${spacecraft.name} position`}
    >
      <SpacecraftName spacecraft={spacecraft} />
      <dl>
        {values.map(([label, value]) => (
          <div key={label}>
            {/* The value says which it is: "14.857° N", "500.6 km". */}
            <dt className="visually-hidden">{label}</dt>
            <dd className="mono">{value}</dd>
          </div>
        ))}
      </dl>
      {status && <p className="orbit-card-status">{status}</p>}
    </section>
  );
}
