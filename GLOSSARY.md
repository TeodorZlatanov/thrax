# Thrax

Thrax is a training-grade mission control platform for flying a simulated small imaging CubeSat. Its orbit and environment are real; its onboard state is simulated.

## Organisation

**Thrax Orbital**:
The fictional operator that flies BALKAN-2-SIM, and in whose name every Procedure, log and report is written.
_Avoid_: EnduroSat (the real satellite's owner), the company, the team

**Thrax**:
The mission control platform Thrax Orbital uses to fly its spacecraft.
_Avoid_: the app, the MCS, the system

## Spacecraft

**BALKAN-2-SIM**:
The simulated 6U imaging CubeSat this platform flies. It follows the real orbit of its Real Counterpart, but everything onboard is simulated.
_Avoid_: BALKAN-2 (that is the real EnduroSat satellite), the satellite, the sat

**Real Counterpart**:
The real satellite whose published orbit a `-SIM` spacecraft shadows, e.g. BALKAN-2 (NORAD 69024) for BALKAN-2-SIM.
_Avoid_: the real one, reference satellite

**Simulator**:
The model of the spacecraft's physics, onboard software and environment that stands in for the hardware in orbit.
_Avoid_: digital twin, emulator, mock

**Onboard Software**:
The simulated software running on the spacecraft: modes, safe mode, onboard fault detection and recovery, command handling and the onboard schedule.
_Avoid_: flight software, FSW, firmware

**Provenance**:
The real source (datasheet, publication or dataset) that a spacecraft or ground station value was taken from.
_Avoid_: reference, citation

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
One CCSDS TM transfer frame: the fixed-size unit the radio link carries, holding pieces of one or more packets and a counter that shows when frames go missing.
_Avoid_: packet (for a frame), block

**State of charge**:
How full the battery is, as a percentage of its capacity.
_Avoid_: SoC (in prose), battery level, charge

## Operations

**Procedure**:
A controlled, versioned list of steps that an operator executes and signs off one by one.
_Avoid_: checklist, runbook, playbook

**Script**:
Operator-written automation that runs against mission control without a human signing off each step.
_Avoid_: procedure, macro, automation (as a noun)

## Time

**Sim Clock**:
The single clock the whole platform runs on. It defaults to real time and can be paused, sped up or jumped forward.
_Avoid_: game time, wall clock

**Live Mission**:
The continuous run of BALKAN-2-SIM on the real-time Sim Clock. It keeps flying while the platform is off and catches up on restart.
_Avoid_: production, main sim, real mission

## Training

**Scenario**:
A training run on its own copy of the spacecraft state and its own Sim Clock, with a start epoch and a script of Faults to inject. It is debriefed afterwards against what the operator did and never affects the Live Mission.
_Avoid_: exercise, sim run, level

**Fault**:
A deliberately injected failure in the Simulator, such as a seized reaction wheel or a degrading battery cell. It is the cause; the operator sees only its symptoms.
_Avoid_: error, failure, bug

**Anomaly**:
Off-nominal behaviour the operator has observed and opened for investigation. One Fault may produce several Anomalies, and an Anomaly may have no Fault behind it.
_Avoid_: incident, problem, issue

**Replay**:
Playing recorded telemetry from a real spacecraft back through the platform for analysis practice. Commands cannot be sent during Replay.
_Avoid_: playback, historical mode
