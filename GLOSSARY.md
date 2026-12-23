# Thrax

Thrax is a training-grade mission control platform for flying a simulated small imaging CubeSat. Its orbit and environment are real; its onboard state is simulated. It covers the daily work of a Flight Operations Engineer: passes, commanding, alarms, anomalies, handovers and training runs.

## Organisation

**Thrax Orbital**:
The fictional operator that flies BALKAN-2-SIM, and in whose name every Procedure, log and report is written.
_Avoid_: EnduroSat (the real satellite's owner), the company, the team

**Thrax**:
The mission control platform Thrax Orbital uses to fly its spacecraft.
_Avoid_: the app, the MCS, the system

**Account**:
Someone's own way into Thrax: a name, a username and a password. The first one is made on the empty sign-in page, every other one from an Invitation.
_Avoid_: user, profile, login

**Role**:
What an account may do beside looking: Operator, Instructor, both or neither. Someone who holds both acts as one at a time.
_Avoid_: permission, group, access level

**Viewer**:
Someone signed in who acts in neither role. They see everything but the Instructor screen, and change nothing.
_Avoid_: guest, reader

**Operator**:
The role that flies the spacecraft: it sends Commands, answers alarms, runs Procedures and keeps the records of the shift.
_Avoid_: user, controller

**Account manager**:
Someone who may invite people, change what others' accounts may do, and shut them out. It is a permission beside the roles, whatever they act as, and nobody changes their own.
_Avoid_: admin, superuser

**Invitation**:
An address that lets whoever holds it make one account, once, with the roles it was made with. It works for 7 days, unless it is cancelled.
_Avoid_: sign-up link, registration

**Former user**:
What stands in the place of a name once its account was erased. Records keep the account, so they stay whole.
_Avoid_: deleted user, unknown

**Session**:
One browser signed in to an account, from signing in until it signs out, is left unused or is a week old. Every request to Thrax needs one.
_Avoid_: login, token

**Password link**:
An address that lets whoever holds it choose an account's new password, once. Thrax sends no email, so someone passes it on.
_Avoid_: reset email, reset token

## Spacecraft

**BALKAN-2-SIM**:
The simulated 6U imaging CubeSat this platform flies. It follows the real orbit of its Real Counterpart, but everything onboard is simulated.
_Avoid_: BALKAN-2 (that is the real EnduroSat satellite), the satellite, the sat

**Real Counterpart**:
The real satellite whose published orbit a `-SIM` spacecraft shadows, e.g. BALKAN-2 (NORAD 69024) for BALKAN-2-SIM.
_Avoid_: the real one, reference satellite

**BALKAN-1-SIM**:
The simulated 16U imaging CubeSat that follows BALKAN-1 (NORAD 62611). It takes the same Commands as BALKAN-2-SIM, with its own mass, power, wheels, imager and limits.
_Avoid_: BALKAN-1 (that is the real EnduroSat satellite)

**Fleet**:
Every spacecraft Thrax Orbital flies, and those it has retired. Each is known by its Real Counterpart's catalogue number.
_Avoid_: constellation, the satellites

**Active spacecraft**:
The one spacecraft a browser window works with: its Telemetry, Commands, Procedures and Images are on screen. Two windows can have different ones.
_Avoid_: selected satellite, current spacecraft

**Spacecraft model**:
The design a spacecraft flies, 3U, 6U, 8U or 16U: its figures, each with its Provenance, and its limits.
_Avoid_: type, class, bus

**Simulator**:
The model of the spacecraft's physics, onboard software and environment that stands in for the hardware in orbit.
_Avoid_: digital twin, emulator, mock

**Onboard Software**:
The simulated software running on the spacecraft: modes, safe mode, onboard fault detection and recovery, command handling and the onboard schedule.
_Avoid_: flight software, FSW, firmware

**Provenance**:
The real source (datasheet, publication or dataset) that a spacecraft or ground station value was taken from.
_Avoid_: reference, citation

## Onboard

**Mode**:
The Onboard Software's overall state, which decides what the spacecraft does: NOMINAL or SAFE. Where the spacecraft points is the ADCS mode's business, not the Mode's.
_Avoid_: state, status, operating mode

**Safe mode**:
The Mode the spacecraft falls into by itself when something is wrong (a low State of charge, or no valid Command for too long). It sheds load, keeps transmitting and waits for the ground. Only a Command returns it to NOMINAL.
_Avoid_: survival mode, emergency mode, fail-safe

**ADCS**:
The attitude determination and control system: the part of the Onboard Software that reads the attitude sensors and drives the Reaction wheels and Magnetorquers, once a second.
_Avoid_: AOCS, attitude system, GNC

**ADCS mode**:
What the ADCS is trying to do: DETUMBLE, SUN, NADIR or TARGET. It sits beside the Mode; safe mode sets it to SUN.
_Avoid_: attitude mode, pointing mode, Mode (alone)

**DETUMBLE**:
The ADCS mode that slows a turning spacecraft with its Magnetorquers. The ADCS enters it by itself above 3 °/s of Body rate and goes to SUN below 0.5 °/s.
_Avoid_: rate damping, B-dot mode

**SUN**:
The ADCS mode that points the solar arrays (+Y) at the Sun with the Reaction wheels, and holds that pointing through an Eclipse.
_Avoid_: sun pointing, safe pointing, charging mode

**NADIR**:
The ADCS mode that points the imager (−Z) at the Earth below, and turns the spacecraft about that axis to bring the solar arrays (+Y) as near the Sun as they can go. For an Image it lays the imager's line across the direction of travel instead.
_Avoid_: Earth pointing, nadir pointing (as a name), imaging mode

**TARGET**:
The ADCS mode that points the imager (−Z) at one place on the ground, given by its latitude and longitude, and follows it as the spacecraft passes, with the imager's line across the direction of travel. While the place is below the horizon it is NADIR.
_Avoid_: target pointing, tracking mode, stare

**Body rate**:
How fast the spacecraft turns, in °/s, as its gyros measure it about its own axes.
_Avoid_: spin rate, angular rate (in prose), tumble rate

**Pointing error**:
The angle between the axis the ADCS mode points and its target: the solar arrays' (+Y) and the Sun in SUN, the imager's (−Z) and the Earth below in NADIR, the imager's and its place in TARGET. How far NADIR has turned about the imager's axis doesn't count.
_Avoid_: attitude error, off-pointing, accuracy

**Expected attitude**:
Where the spacecraft should point, worked out on the ground from an ADCS mode, the orbit and the Sun. It is shown when no fresh Telemetry gives the measured attitude, and for what a Command would do. Never what Telemetry said.
_Avoid_: predicted attitude, estimated attitude, simulated attitude

**Rate error**:
The body rate less the rate the ADCS mode commands: the orbit's in NADIR, and its turn after the Sun, the line of sight's in TARGET, none otherwise. What smears a scene, so an Image taken with more than 0.05 °/s of it is Blurred.
_Avoid_: residual rate, jitter

**Reaction wheel**:
One of three flywheels, one along each body axis, that the ADCS speeds up or slows down to turn the spacecraft the other way. Each holds 16.2 mNms at 6,000 rpm.
_Avoid_: momentum wheel, RW (in prose), flywheel

**Magnetorquer**:
One of three coils, one along each body axis, that push against Earth's magnetic field. They slow a tumble in DETUMBLE and do Momentum dumping.
_Avoid_: torquer, torque rod, magnetic actuator

**Momentum dumping**:
Emptying the Reaction wheels with the Magnetorquers once one passes 80% of its momentum, until all are below 20%. It runs by itself in SUN and NADIR, about once a day.
_Avoid_: desaturation, unloading, momentum management

**Thermal node**:
One of the four parts of BALKAN-2-SIM the Simulator gives a temperature: the solar array, the structure, the battery and the onboard computer. Each has one temperature, its heat capacity and its path to the structure.
_Avoid_: thermal zone, thermal mass, sensor

**Battery heater**:
A 1 W heater on the battery. In AUTO its thermostat switches it on below 0 °C and off above 10 °C; in OFF it stays off. HEATER sets AUTO or OFF, and safe mode sets AUTO.
_Avoid_: survival heater, heater element, thermostat (for the heater itself)

**Equilibrium temperature**:
The temperature at which a Thermal node takes in as much heat as it loses, and where it would settle if nothing changed.
_Avoid_: steady state, balance temperature

**Onboard store**:
The spacecraft's own memory for Telemetry recorded between Passes, which keeps the newest and overwrites the oldest when full.
_Avoid_: recorder, mass memory, packet store (in prose), buffer

**Onboard time**:
The time kept by the spacecraft's own clock. It drifts from the Sim Clock until a Command corrects it, and it is the time every packet carries and every time-tagged Command runs by.
_Avoid_: spacecraft time, OBT (in prose), SCET

**Image**:
One capture by the imager: a square scene one swath long, of the panchromatic band (PAN) or every band (ALL). Thrax keeps its record and its size, never its pixels. Once it is down, its Sentinel-2 View stands in for them.
_Avoid_: picture, photo, scene (as a name), frame

**Ground picture**:
A tile of NASA's Blue Marble, 500 m a pixel, shown where the imager looks on Attitude. It is cloud-free and years old, so it says where the imager points and never what it sees.
_Avoid_: satellite image, basemap, live view

**Sentinel-2 View**:
A real Sentinel-2 scene of the ground an Image covered, cut to its footprint, north up. It comes from the latest clear overpass at or before the capture that shows the whole footprint, its tiles joined where the footprint crosses them. BALKAN-2-SIM didn't take it.
_Avoid_: the Image's picture, preview, thumbnail

**Payload Store**:
The imager's own 128 GB memory, where Images wait to be downlinked or deleted. It is apart from the Onboard store, which holds Housekeeping.
_Avoid_: payload memory, mass memory, image store

## Ground

**Ground Station Emulator**:
The stand-in for the ground stations' antennas, modems and front ends. It is the only path between the Simulator and mission control, and it carries data only while a station has a link.
_Avoid_: link simulator, proxy, RF bridge

**Flight Dynamics**:
The ground function that predicts the spacecraft's orbit and derives passes, eclipses and ground tracks for planning.
_Avoid_: FDS (in prose), orbit service, propagator

**Station status**:
Whether a ground station can be used: online, maintenance (a planned window when it forwards nothing), or offline (it isn't answering).
_Avoid_: availability, health, station state

**Prime station**:
The one station whose Frames are forwarded to mission control while several are in contact at once. It is the one with the best Link margin.
_Avoid_: main station, active station, primary station

**Station conflict**:
Two spacecraft in one station's view at once. The station serves one of them: the one the Operator chose, by hand or by approving a Pass plan, or else the one whose Pass began first.
_Avoid_: clash, double booking, collision

**Pass plan**:
Who gets the station in each Station conflict of the next 24 hours. Thrax proposes one by giving each Pass points. The stations follow it only once the Operator approves it.
_Avoid_: schedule (which is the Onboard Schedule), booking, timetable

**Priority**:
How much a spacecraft's Passes weigh in the Pass plan: High, Normal or Low, set by the Operator.
_Avoid_: rank, importance, urgency

**Link margin**:
How far the received signal-to-noise ratio is above what the modem needs to decode Frames, in dB. Near zero, Frames start to be lost.
_Avoid_: headroom, SNR (when the margin is meant)

**Range rate**:
How fast the distance between a ground station and the spacecraft is changing: negative while it approaches, positive while it recedes. It sets the Doppler shift.
_Avoid_: radial velocity, range-rate (hyphenated)

**Doppler shift**:
The difference between the frequency the spacecraft transmits on and the one a ground station receives, caused by the Range rate.
_Avoid_: Doppler (alone, as a noun for the value), frequency offset

**Pass**:
One stretch of time during which the spacecraft is above a ground station's elevation mask, from AOS to LOS. Only during a pass can that station talk to it.
_Avoid_: contact window, overflight, visibility

**AOS**:
Acquisition of signal: the moment a pass starts, when the spacecraft rises above the station's elevation mask.
_Avoid_: rise, rise time

**LOS**:
Loss of signal: the moment a pass ends, when the spacecraft sets below the station's elevation mask.
_Avoid_: set, set time

**S-band Pass**:
A Pass over a station that can receive S-band, the only kind of Pass an Image can come down in.
_Avoid_: downlink pass, high-rate pass

**Area of Interest**:
A place on the ground, a single point, that the Operator wants Images of, kept as a file in git.
_Avoid_: AOI, target (as a noun), target list

**Imaging Opportunity**:
A window in which an Area of Interest is sunlit and within the off-nadir limit of BALKAN-2-SIM, as Flight Dynamics predicts it.
_Avoid_: access, imaging window, pass (for this)

**Imaging Plan**:
The captures the Operator chose from Imaging Opportunities, turned into time-tagged Commands for the Onboard Schedule.
_Avoid_: tasking, schedule (for this), campaign

**Pass log**:
The Ground Station Emulator's record of every finished Pass at every station: its AOS, LOS, the Frames received and lost, the Command Frames sent, and the best Link margin each way. A Pass the emulator stopped during is logged as cut.
_Avoid_: pass history, contact log

**Look angles**:
Where the spacecraft is in a ground station's sky: its elevation above the horizon, its azimuth clockwise from north, and its range from the antenna.
_Avoid_: pointing angles, alt-az (in prose)

**Elevation mask**:
The lowest elevation at which a ground station can use the spacecraft. Below it, terrain, buildings or radio noise get in the way.
_Avoid_: minimum elevation, horizon mask, min_horizon (except for the SatNOGS field)

**Eclipse**:
One stretch of time during which the spacecraft is in the Earth's shadow, from entry (going into the shadow) to exit (coming out). Its solar panels give no power then.
_Avoid_: shadow pass, night (for the spacecraft), occultation

**Sunlit**:
Not in eclipse: the spacecraft can see the Sun. It says nothing about the ground below, which may be in night.
_Avoid_: daylight, in the sun, illuminated (in prose)

**Beta angle**:
The angle between the orbit's plane and the direction of the Sun. It sets how long each eclipse lasts, and past a critical value there are none.
_Avoid_: solar beta, sun angle

## Telemetry

**Telemetry**:
Data the spacecraft sends down about itself and its payload. In Thrax it reaches mission control only through the Ground Station Emulator, during a Pass.
_Avoid_: TM (in prose), data, downlink (for the data itself)

**Housekeeping**:
Telemetry the spacecraft sends at a fixed rate about its own health: power, temperatures, modes and counters.
_Avoid_: HK (in prose), status packet, beacon

**Telemetry parameter**:
One named, calibrated value carried in Telemetry, such as the battery voltage, with its unit and its limits.
_Avoid_: channel, point, mnemonic, measurand

**Frame**:
One CCSDS transfer frame: the fixed-size unit the radio link carries, a TM frame down or a TC frame up, with a counter that shows when frames go missing.
_Avoid_: packet (for a frame), block

**State of charge**:
How full the battery is, as a percentage of its capacity.
_Avoid_: SoC (in prose), battery level, charge

## Commanding

**Command**:
An instruction sent from mission control to the spacecraft, such as a mode change or a ping. It reaches the spacecraft only through the Ground Station Emulator, during a Pass, from a station that can transmit.
_Avoid_: telecommand, TC (in prose), instruction, request

**Command queue**:
Where Commands wait in mission control before they are sent. The next-pass queue holds Commands until the Operator releases them during contact.
_Avoid_: stack, buffer, batch

**Command verification**:
Following one Command through its stages, from queued and sent to accepted and completed (or failed or timed out), using the reports the spacecraft sends back.
_Avoid_: ack (alone), confirmation, receipt

**Onboard Schedule**:
The list of time-tagged Commands stored onboard and run by the Onboard Software at their onboard time, even when no station is in contact.
_Avoid_: timeline, mission timeline, time-tagged queue, MTL (in prose)

**Entry**:
One time-tagged Command in the Onboard Schedule, named by the APID and sequence count of the Command it holds. It is gone once it has run, been skipped, or been deleted.
_Avoid_: activity (PUS's word, in prose), job, task, slot

**Run report**:
The reports an entry's Command sends when it runs onboard: its acceptance and completion, or the failure that stopped it, timed when it ran.
_Avoid_: execution report, result

**Skip report**:
The report an entry sends instead of running, because it fell due while the Onboard Schedule was suspended or disabled. It says which.
_Avoid_: missed report, cancellation

**List report**:
The Onboard Schedule's entries as BALKAN-2-SIM reports them when asked: each entry's release time and the Command it holds.
_Avoid_: dump (which means the Onboard store), schedule dump, summary (alone)

**Held reports**:
Run and skip reports kept onboard because no station was listening when they were made. They go down after the next Command BALKAN-2-SIM accepts.
_Avoid_: queued reports, buffered reports, backlog

**Transmit window**:
A stretch of time during which the spacecraft's transmitter is switched on by the Onboard Schedule, normally around a Pass.
_Avoid_: TX slot, downlink window

**File Downlink**:
Bringing one file, such as an Image, down whole over S-band by CFDP, across as many S-band Passes as it takes.
_Avoid_: dump (which is Housekeeping's), download, file transfer (in prose)

**Dump**:
Sending down the Telemetry kept in the Onboard store, on command, during a Pass.
_Avoid_: playback, replay (which means something else), download

## Operations

**Procedure**:
A controlled, versioned list of steps that an operator executes and signs off one by one.
_Avoid_: checklist, runbook, playbook

**Script**:
Operator-written automation that runs against mission control without a human signing off each step.
_Avoid_: procedure, macro, automation (as a noun)

**Automatic Pass**:
The ground's routine at one Pass of a spacecraft nobody is flying. PING feeds its watchdog, then a Dump brings down what its Onboard store recorded since the last one. Nothing else is sent, and safe mode stays the Operator's. Each spacecraft has a switch for it.
_Avoid_: script (which the Operator writes), lights-out pass, unattended pass, autopilot

**Procedure run**:
One execution of a Procedure at a given version, with each step's outcome and time: signed off, skipped with a reason, passed or failed. It ends completed or aborted.
_Avoid_: execution, instance, session

**Alarm**:
Mission control's record that a Telemetry value left its limits, or that an event needs action, kept until someone acknowledges it and the cause has cleared. A limit state is what a value is now; an Alarm is what someone still has to see.
_Avoid_: alert, notification, warning (as a noun for the record)

**Acknowledge**:
To record that an Alarm has been seen, with an optional comment. It doesn't clear the Alarm; the value coming back in limits does.
_Avoid_: dismiss, accept, clear

**Shelve**:
To silence an Alarm for a set time, or until the next AOS, without acknowledging it.
_Avoid_: mute, snooze, suppress

**Logbook**:
The mission's time-ordered record: automatic entries for passes, Commands, Alarms, mode changes, Procedure runs and Anomalies, and the Operator's notes. Nothing in it is edited; a mistake is corrected by a later note.
_Avoid_: log (alone), journal, event log (except for the overview's card)

**Logbook entry**:
One line of the Logbook, with its time and kind.
_Avoid_: log line, record, event

**Handover**:
The signed report that ends a shift: what happened since the last Handover, what is still open, and the outgoing Operator's summary.
_Avoid_: shift report, turnover, hand-off

## Time

**Sim Clock**:
The single clock the whole platform runs on. It defaults to real time and can be paused, sped up or jumped forward.
_Avoid_: game time, wall clock

**Live Mission**:
The continuous run of a spacecraft on the real-time Sim Clock; each spacecraft of the Fleet has its own. It keeps flying while the platform is off and catches up on restart.
_Avoid_: production, main sim, real mission

## Training

**Scenario**:
A training run on its own copy of the spacecraft state and its own Sim Clock, with a start epoch and a script of Faults to inject. It is debriefed afterwards against what the operator did and never affects the Live Mission.
_Avoid_: exercise, sim run, level

**Instructor**:
The person who sets up and steers a Scenario run: its clock, its Faults, and when to look at the truth. In Thrax the Instructor and the Operator are often the same person, so the truth stays hidden from the Operator's screens until they reveal it.
_Avoid_: teacher, admin, game master

**Debrief**:
The record after a Scenario run: the truth beside what the Operator did, the measured times to detect, diagnose and recover from each Fault, and the Operator's signed reflection.
_Avoid_: report, score, review

**Fault**:
A deliberately injected failure in the Simulator, such as a seized reaction wheel or a degrading battery cell. It is the cause; the operator sees only its symptoms.
_Avoid_: error, failure, bug

**Anomaly**:
Off-nominal behaviour the operator has observed and opened for investigation. One Fault may produce several Anomalies, and an Anomaly may have no Fault behind it.
_Avoid_: incident, problem, issue

**Replay**:
Playing recorded telemetry from a real spacecraft back through the platform for analysis practice. Commands cannot be sent during Replay.
_Avoid_: playback, historical mode

**Replay stretch**:
A span of a real spacecraft's Frames fetched once and kept for Replay: from milestone 8, the last 14 days of CatSat's Frames from SatNOGS, with CatSat's element set from that fetch. A stretch is partial when its fetch stopped early.
_Avoid_: dataset, recording, dump (a Dump is BALKAN-2-SIM's Onboard store coming down)

**Playhead**:
Where a Replay is in its open stretch: a moment of CatSat's onboard time, playing or paused, at 1×, 10× or 60×. Yamcs's replay processor holds it; S16 moves it.
_Avoid_: cursor, position

**CSP**:
CubeSat Space Protocol, the packet protocol CatSat's GomSpace equipment speaks in place of CCSDS: a 4-octet header, then the payload. Thrax decodes it only in Replay.
_Avoid_: CCSDS packet (it isn't one)

**Beacon**:
One of CatSat's periodic CSP packets of housekeeping, told apart by its beacon type. Each starts with an element header holding CatSat's onboard time in Unix seconds.
_Avoid_: Housekeeping (BALKAN-2-SIM's), telemetry packet
