# Hybrid Simulator shadowing a real orbit

BALKAN-2-SIM is a simulated spacecraft that flies the real orbit of its Real Counterpart, EnduroSat's BALKAN-2 (NORAD 69024), using live element sets from CelesTrak. Its ground stations and space weather are also real, but everything onboard (power, attitude, thermal, radio, payload, flight software) is simulated. Real satellites can't be commanded and BALKAN-2 publishes no decodable telemetry, so a purely real platform would be read-only. A purely synthetic one would teach orbit work against made-up geometry. The hybrid lets the operator practise commanding, safe mode and Fault handling against real pass times and real lighting.

## Considered Options

- **Read-only tracker of a real CubeSat:** real telemetry, but no commanding, no Faults and no Scenarios.
- **Fully synthetic satellite:** total control, but its pass times and eclipses would match no real sky.

## Consequences

- The `-SIM` suffix is mandatory everywhere the spacecraft is named, so simulated state is never mistaken for EnduroSat's.
- Orbit data is read as OMM, not TLE, because new catalog numbers no longer fit the TLE format. It is fetched at most once per CelesTrak update (every 2 hours) and cached.
- Real recorded telemetry enters only through Replay, never as BALKAN-2-SIM's state.
