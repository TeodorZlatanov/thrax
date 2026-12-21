"""Running BALKAN-2-SIM through the time Thrax was off, so it starts where it would have been."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from thrax.astro.sun import sun_position
from thrax.pointing.law import AdcsMode, target_axes
from thrax.pointing.rotation import ZERO, Vec3, cross, from_axes, norm, scale, to_body, unit
from thrax.sim.attitude import AttitudeState, settled_wheel_speeds
from thrax.sim.downlink import loads_of
from thrax.sim.onboard.software import OnboardSoftware
from thrax.sim.onboard.store import RECORD_EVERY_S
from thrax.sim.spacecraft import Spacecraft

STEP_S = 10
"""The catch-up's step: the thermal model's, so the thermostat switches as often as it would."""

DETUMBLE_WITHIN = timedelta(minutes=190)
"""Two orbits: how long DETUMBLE is given to bring 5 °/s to rest (tech.md)."""

ALL_FILLING: Vec3 = (1.0, 1.0, 1.0)
"""A body held still against the stars, as in SUN, fills every wheel."""
NADIR_FILLING: Vec3 = (0.0, 1.0, 0.0)
"""NADIR turns the body about Y once an orbit, so only the Y wheel fills."""


def catch_up(spacecraft: Spacecraft, onboard_software: OnboardSoftware, now: datetime) -> None:
    """Advance the battery, the attitude, the temperatures and the Onboard Software to `now`.

    It goes 10 s at a time. Each step ends on a whole 10 s and checks the safe mode triggers, so
    safe mode starts in time order and its lower draw applies from then on. A low-charge entry is
    timed to the step; the watchdog's is exact. Each step runs the thermostat, so the heater
    switches, and draws, as it would have. On each whole minute the Onboard store records a sample
    of that minute's readings, as it would have in flight. A step also ends at each Onboard
    Schedule entry's release time, the Sim Clock time the onboard clock reads it, so the entry runs
    at its own time, after the battery and the triggers have been worked up to it, and a TX OFF
    lowers the load from then on. Nothing is sent: the entries' reports are held for the next
    pass, and the recording waits for a Dump.

    The attitude isn't integrated. At each step it is the one its ADCS mode would have settled in,
    with the wheels' momentum worked forward in closed form, and a detumble counts as finished.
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
    while moment < now:
        releases = (entry.release_time for entry in onboard_software.state.schedule)
        due = [at for at in map(onboard_software.sim_time_of, releases) if moment < at]
        step_start, moment = moment, min(_next_step(moment), now, *due)
        settled = (
            _settled_attitude(
                spacecraft,
                onboard_software,
                moment,
                seconds=(moment - step_start).total_seconds(),
            )
            if settle
            else spacecraft.state.attitude
        )
        spacecraft.advance_to(moment, eclipses=eclipses, settled=settled)
        onboard_software.check_safe_mode(moment, spacecraft.power_readings().state_of_charge_pct)
        onboard_software.run_due_entries(moment)
        onboard_software.run_thermostat(moment, spacecraft.state.temperatures.battery_c)
        spacecraft.switch(loads_of(onboard_software))
        if moment.timestamp() % RECORD_EVERY_S == 0:
            onboard_software.record(moment, spacecraft.readings())


def _settled_attitude(
    spacecraft: Spacecraft, onboard_software: OnboardSoftware, moment: datetime, *, seconds: float
) -> AttitudeState:
    """Return the attitude at `moment` settled in the ADCS mode, turning with its target.

    In SUN the target barely turns; in NADIR it turns once an orbit about the orbit normal.
    Without an orbit the body comes to rest where it points.
    """
    adcs = onboard_software.adcs_figures
    current = spacecraft.state.attitude
    mode = onboard_software.state.adcs_mode
    wheels = settled_wheel_speeds(
        current.wheel_speed_rad_s,
        spacecraft.attitude_figures,
        seconds=seconds,
        dump_above=adcs.dump_above,
        dump_until=adcs.dump_until,
        filling=NADIR_FILLING if mode is AdcsMode.NADIR else ALL_FILLING,
    )
    true_state = spacecraft.true_state(moment)
    if true_state is None:
        return replace(current, body_rate_rad_s=ZERO, wheel_speed_rad_s=wheels)
    position = (true_state.position_km.x, true_state.position_km.y, true_state.position_km.z)
    velocity = (
        true_state.velocity_km_per_s.x,
        true_state.velocity_km_per_s.y,
        true_state.velocity_km_per_s.z,
    )
    sun = sun_position(moment)
    axes = target_axes(mode, unit((sun.x, sun.y, sun.z)), scale(unit(position), -1), unit(velocity))
    if axes is None:
        return replace(current, body_rate_rad_s=ZERO, wheel_speed_rad_s=wheels)
    quaternion = from_axes(*axes)
    rate = ZERO
    if mode is AdcsMode.NADIR:
        normal = cross(position, velocity)
        rate = to_body(quaternion, scale(unit(normal), norm(normal) / norm(position) ** 2))
    return AttitudeState(quaternion=quaternion, body_rate_rad_s=rate, wheel_speed_rad_s=wheels)


def _next_step(moment: datetime) -> datetime:
    return datetime.fromtimestamp((int(moment.timestamp()) // STEP_S + 1) * STEP_S, UTC)
