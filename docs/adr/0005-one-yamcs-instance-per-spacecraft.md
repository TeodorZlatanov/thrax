# One Yamcs instance per spacecraft, one process per service

Thrax flies several spacecraft. There is one Yamcs server, and each spacecraft has an instance of its own in it, with its own archive, Command queue, alarms and limits. BALKAN-2-SIM's is `thrax`, defined in a file. Every other is made at runtime from `instance-templates/spacecraft`, through Yamcs's API. The Simulator, Flight Dynamics and the Ground Station Emulator each stay one process, which hosts an app per spacecraft.

Flight Dynamics keeps the fleet in one file, because it is the only service that talks to CelesTrak, and adding a spacecraft starts with its orbit. The others read it and bring themselves in line, so a half-finished addition completes after any restart.

## Considered Options

- **One instance for every spacecraft:** one queue and one archive, told apart by name. A Command or a limit could be read as another spacecraft's, and adding one would change the spacecraft database the others fly on.
- **A container per spacecraft:** clean isolation, but adding one on screen would need an app that controls Docker, which amounts to root on the host.
- **A spacecraft column on every record:** the records already carry a mission, so each spacecraft's Live Mission is a mission of its own (`live-62611`). No record could be read without naming one, and nothing had to migrate.

## Consequences

- Every address names its spacecraft (`/api/sim/62611/clock`). One that names none answers 404, never BALKAN-2-SIM's data.
- Each spacecraft has its own CCSDS spacecraft ID, and both ends drop a Frame with another's. A mix-up shows as a lost Frame, never as a wrong value.
- A slot is never given to another spacecraft, and Yamcs can size a file bucket only in its own configuration, so Thrax keeps at most 17 spacecraft over its life.
- Yamcs won't start at all with one instance definition it can't load. The template is compared with BALKAN-2-SIM's file by a test, and a change to it should be tried on a fresh instance first.
- Every model shares one packet layout and one set of Commands. One without an imager refuses the imager's, and the screens don't offer them. A spacecraft with different equipment needs a new model in code and its own XTCE file.
