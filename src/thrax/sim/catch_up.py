"""Running a spacecraft through the time Thrax was off, or asleep with its computer."""

import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.sun import sun_position
from thrax.pointing.law import AdcsMode, nadir_rate_rad_s, target_axes
from thrax.pointing.rotation import (
    ZERO,
    Quaternion,
    Vec3,
    conjugate,
    cross,
    from_axes,
    norm,
    product,
    rotation_vector,
    scale,
    to_body,
    unit,
)
from thrax.sim.attitude import AttitudeState, carried_wheel_speeds, settled_wheel_speeds
from thrax.sim.downlink import loads_of
from thrax.sim.onboard.software import OnboardSoftware
from thrax.sim.onboard.store import RECORD_EVERY_S
from thrax.sim.onboard.target import Navigation, target_sight
from thrax.sim.spacecraft import Spacecraft

STEP_S = 10
"""The catch-up's step: the thermal model's, so the thermostat switches as often as it would."""

STILL_WITHIN_RAD = math.radians(0.01)
"""A step that turns the body less than this leaves the wheels' momentum where it is. In SUN the
body follows the Sun by a degree a day, a ten-thousandth of one in a step."""

DETUMBLE_WITHIN = timedelta(minutes=190)
"""Two orbits: how long DETUMBLE is given to bring 5 °/s to rest (tech.md)."""


ASLEEP_AFTER = timedelta(seconds=STEP_S)
"""A running Simulator this far behind the clock was stopped with its computer, not merely late."""


def wake(spacecraft: Spacecraft, onboard_software: OnboardSoftware, now: datetime) -> bool:
    """Catch up when the spacecraft is `ASLEEP_AFTER` behind `now`; return whether it was.

    A computer that sleeps stops the Simulator between two seconds. Flown as one long step, the
    wheels would hold their last torque for all of it and leave the spacecraft tumbling.
    """
    if now - spacecraft.state.at <= ASLEEP_AFTER:
        return False
    catch_up(spacecraft, onboard_software, now)
    return True


def catch_up(spacecraft: Spacecraft, onboard_software: OnboardSoftware, now: datetime) -> None:
    """Advance the battery, the attitude, the temperatures and the Onboard Software to `now`.

    It goes 10 s at a time. Each step ends on a whole 10 s and checks the safe mode triggers, so
    safe mode starts in time order and its lower draw applies from then on. A low-charge entry is
    timed to the step; the watchdog's is exact. Each step runs the thermostat, so the heater
    switches, and draws, as it would have. On each whole minute the Onboard store records a sample
    of that minute's readings, as it would have in flight. A step also ends at each Onboard
    Schedule entry's release time, the Sim Clock time the onboard clock reads it, so the entry runs
    at its own time, after the battery and the triggers have been worked up to it, and a TX OFF
    lowers the load from then on. An Image is taken at its time too, in the attitude settled for
    it. Nothing is sent: the entries' reports are held for the next pass, and the recording waits
    for a Dump.

    The attitude isn't integrated. At each step it is the one its ADCS mode would have settled in,
    with the wheels' momentum worked forward to it, and a detumble counts as finished.
    Over a gap shorter than a detumble takes, a detumble is left running instead, its attitude held,
    so a restart doesn't cut short the first start's tumble.
    """
    start = spacecraft.state.at
    if now <= start:
        return
    eclipses = spacecraft.eclipses_between(start, now)
    moment = start
    spacecraft.switch(loads_of(onboard_software))
    detumbling = onboard_software.state.adcs_mode is AdcsMode.DETUMBLE
    settle = not detumbling or now - start >= DETUMBLE_WITHIN
    if settle:
        onboard_software.settle_attitude()
    before = spacecraft.state.attitude
    if detumbling:
        # The magnetorquers take a detumble's turning out of the body, so the wheels never do.
        before = replace(before, body_rate_rad_s=ZERO)
    while moment < now:
        releases = (entry.release_time for entry in onboard_software.state.schedule)
        due = [at for at in map(onboard_software.sim_time_of, releases) if moment < at]
        step_start, moment = moment, min(_next_step(moment), now, *due)
        settled = (
            _settled_attitude(
                before,
                spacecraft,
                onboard_software,
                moment,
                seconds=(moment - step_start).total_seconds(),
            )
            if settle
            else spacecraft.state.attitude
        )
        spacecraft.advance_to(moment, eclipses=eclipses, settled=settled)
        before = settled
        onboard_software.check_safe_mode(moment, spacecraft.power_readings().state_of_charge_pct)
        # Before the entries too, so a scene taken for one is over when the next falls due.
        _run_imager(spacecraft, onboard_software, moment)
        onboard_software.run_due_entries(moment)
        _run_imager(spacecraft, onboard_software, moment)
        onboard_software.run_thermostat(moment, spacecraft.state.temperatures.battery_c)
        spacecraft.switch(loads_of(onboard_software))
        if moment.timestamp() % RECORD_EVERY_S == 0:
            onboard_software.record(moment, spacecraft.readings())


def _run_imager(
    spacecraft: Spacecraft, onboard_software: OnboardSoftware, moment: datetime
) -> None:
    """Start or finish an Image, reading the sensors only when there is one."""
    if onboard_software.imager_busy:
        onboard_software.run_imager(moment, spacecraft.readings())


def _settled_attitude(
    before: AttitudeState,
    spacecraft: Spacecraft,
    onboard_software: OnboardSoftware,
    moment: datetime,
    *,
    seconds: float,
) -> AttitudeState:
    """Return the attitude at `moment` settled in the ADCS mode, `seconds` on from `before`.

    It turns with its target, and the wheels' momentum stays fixed against the stars while it
    does. Without an orbit the body comes to rest where it points.
    """
    adcs, figures = onboard_software.adcs_figures, spacecraft.attitude_figures
    quaternion, turning = _law_at(spacecraft, onboard_software, moment) or (before.quaternion, ZERO)
    rate = to_body(quaternion, turning)
    wheels = before.wheel_speed_rad_s
    if _angle_between_attitudes(before.quaternion, quaternion) > STILL_WITHIN_RAD:
        wheels = carried_wheel_speeds(before, figures, quaternion=quaternion, body_rate_rad_s=rate)
    return AttitudeState(
        quaternion=quaternion,
        body_rate_rad_s=rate,
        wheel_speed_rad_s=settled_wheel_speeds(
            wheels,
            figures,
            seconds=seconds,
            dump_above=adcs.dump_above,
            dump_until=adcs.dump_until,
        ),
    )


def _law_at(
    spacecraft: Spacecraft, onboard_software: OnboardSoftware, moment: datetime
) -> tuple[Quaternion, Vec3] | None:
    """Return where the ADCS mode points at `moment` and how fast that turns, in TEME.

    None without an orbit, and in DETUMBLE, which points nothing.
    """
    true_state = spacecraft.true_state(moment)
    if true_state is None:
        return None
    position = (true_state.position_km.x, true_state.position_km.y, true_state.position_km.z)
    velocity = (
        true_state.velocity_km_per_s.x,
        true_state.velocity_km_per_s.y,
        true_state.velocity_km_per_s.z,
    )
    sun = sun_position(moment)
    toward_sun = unit((sun.x, sun.y, sun.z))
    nadir, travel = scale(unit(position), -1), unit(velocity)
    mode, target = onboard_software.state.adcs_mode, onboard_software.state.target
    sight = None
    if mode is AdcsMode.TARGET and target is not None:
        sidereal = greenwich_mean_sidereal_time(moment)
        sight = target_sight(target, Navigation(position, velocity, sidereal))
    along_track = onboard_software.holds_along_track(moment)
    axes = target_axes(
        mode,
        toward_sun,
        nadir,
        travel,
        None if sight is None else sight.direction,
        along_track=along_track,
    )
    if axes is None:
        return None
    if sight is not None:
        turning = sight.rate_rad_s
    elif mode is AdcsMode.SUN:
        turning = ZERO
    else:
        orbit_rate = norm(cross(position, velocity)) / norm(position) ** 2
        turning = nadir_rate_rad_s(toward_sun, nadir, travel, orbit_rate, along_track=along_track)
    return from_axes(*axes), turning


def _angle_between_attitudes(a: Quaternion, b: Quaternion) -> float:
    return norm(rotation_vector(product(conjugate(a), b)))


def _next_step(moment: datetime) -> datetime:
    return datetime.fromtimestamp((int(moment.timestamp()) // STEP_S + 1) * STEP_S, UTC)
