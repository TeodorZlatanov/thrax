"""Running BALKAN-2-SIM through the time Thrax was off, so it starts where it would have been."""

from datetime import UTC, datetime

from thrax.sim.downlink import loads_of
from thrax.sim.onboard.software import OnboardSoftware
from thrax.sim.onboard.store import RECORD_EVERY_S
from thrax.sim.spacecraft import Spacecraft


def catch_up(spacecraft: Spacecraft, onboard_software: OnboardSoftware, now: datetime) -> None:
    """Advance the battery and the Onboard Software together to `now`, a minute at a time.

    Each step ends on a whole minute and checks the safe mode triggers, so safe mode starts in time
    order and its lower draw applies from then on. A low-charge entry is timed to the step; the
    watchdog's is exact. On each whole minute the Onboard store records a sample of that minute's
    readings, as it would have in flight. A step also ends at each Onboard Schedule entry's release
    time, the Sim Clock time the onboard clock reads it, so the entry runs at its own time, after
    the battery and the triggers have been worked up to it, and a TX OFF lowers the load from then
    on. Nothing is sent: the entries' reports are
    held for the next pass, and the recording waits for a Dump.
    """
    start = spacecraft.state.at
    if now <= start:
        return
    eclipses = spacecraft.eclipses_between(start, now)
    moment = start
    spacecraft.switch(loads_of(onboard_software))
    while moment < now:
        releases = (entry.release_time for entry in onboard_software.state.schedule)
        due = [at for at in map(onboard_software.sim_time_of, releases) if moment < at]
        moment = min(_next_whole_minute(moment), now, *due)
        spacecraft.advance_to(moment, eclipses=eclipses)
        onboard_software.check_safe_mode(moment, spacecraft.power_readings().state_of_charge_pct)
        onboard_software.run_due_entries(moment)
        spacecraft.switch(loads_of(onboard_software))
        if moment.timestamp() % RECORD_EVERY_S == 0:
            onboard_software.record(moment, spacecraft.power_readings())


def _next_whole_minute(moment: datetime) -> datetime:
    return datetime.fromtimestamp(
        (int(moment.timestamp()) // RECORD_EVERY_S + 1) * RECORD_EVERY_S, UTC
    )
