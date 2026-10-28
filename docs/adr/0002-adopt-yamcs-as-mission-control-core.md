# Adopt Yamcs as the mission control core

Yamcs handles telemetry and telecommand processing for BALKAN-2-SIM: packet decoding, limit checks and alarms, command release and verification, and the archive. The spacecraft database is written in XTCE. We build the Simulator, all orbit, pass and link math, the operator UI (on Yamcs's HTTP/WebSocket API) and the automation scripts (on `yamcs-client`). The goal is to learn the Flight Operations Engineer job, which means using a mission control system, maintaining its database and scripting against it, not writing one. Yamcs is maintained and used operationally by ESA and small-satellite operators.

## Considered Options

- **Build our own ground system, maybe adopt later:** teaches ground-software internals, which is the wrong job. Some work would also be done twice.
- **OpenC3 COSMOS:** comparable, but since early 2026 its licence is source-available rather than open source.

## Consequences

- Yamcs is AGPL-3.0, which is fine for personal use. Revisit it if the platform is ever offered as a hosted service.
- There is no official general-purpose Yamcs runtime image. It runs as a Maven project (`mvn yamcs:run`) in a JDK container, following the official `yamcs/quickstart` layout.
