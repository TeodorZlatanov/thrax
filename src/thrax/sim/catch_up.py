"""Running BALKAN-2-SIM through the time Thrax was off, so it starts where it would have been."""

from datetime import datetime, timedelta

from thrax.sim.downlink import loads_of
from thrax.sim.onboard.software import OnboardSoftware
from thrax.sim.spacecraft import Spacecraft

CATCH_UP_STEP = timedelta(seconds=60)


def catch_up(
    spacecraft: Spacecraft,
    onboard_software: OnboardSoftware,
    now: datetime,
    *,
    step: timedelta = CATCH_UP_STEP,
) -> None:
    """Advance the battery and the Onboard Software together to `now`, one `step` at a time.

    Each step checks the safe mode triggers, so safe mode starts in time order and its lower draw
    applies from then on. A low-charge entry is timed to the step; the watchdog's is exact. A step
    also ends at each Onboard Schedule entry's release time, so the entry runs at its own time,
    after the battery and the triggers have been worked up to it, and a TX OFF lowers the load
    from then on. Nothing is sent: Housekeeping isn't sampled through the gap, and the entries'
    reports are held for the next pass.
    """
    start = spacecraft.state.at
    if now <= start:
        return
    eclipses = spacecraft.eclipses_between(start, now)
    moment = start
    spacecraft.switch(loads_of(onboard_software))
    while moment < now:
        due = [
            entry.release_utc
            for entry in onboard_software.state.schedule
            if moment < entry.release_utc
        ]
        moment = min(moment + step, now, *due)
        spacecraft.advance_to(moment, eclipses=eclipses)
        onboard_software.check_safe_mode(moment, spacecraft.power_readings().state_of_charge_pct)
        onboard_software.run_due_entries(moment)
        spacecraft.switch(loads_of(onboard_software))
