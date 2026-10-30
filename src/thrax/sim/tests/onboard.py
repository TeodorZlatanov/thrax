"""An Onboard Software for tests, with the model file's safe mode figures."""

from datetime import UTC, datetime, timedelta

from thrax.sim.onboard.software import OnboardSoftware, SafeModeFigures, SoftwareState

LIVE_MISSION_START = datetime(2026, 5, 3, tzinfo=UTC)
SAFE_MODE = SafeModeFigures(low_state_of_charge_pct=20.0, watchdog=timedelta(hours=48))


def onboard_software(
    state: SoftwareState | None = None, *, clock_drift_s_per_day: float = 0.0
) -> OnboardSoftware:
    """Return an Onboard Software starting from `state`, or a fresh one.

    Its clock keeps perfect time unless a test gives it a drift, so packet times are the Sim
    Clock's.
    """
    return OnboardSoftware(
        live_mission_start=LIVE_MISSION_START,
        transmit_power_dbm=30.0,
        safe_mode=SAFE_MODE,
        clock_drift_s_per_day=clock_drift_s_per_day,
        state=state,
    )


class Charged:
    """Sensor readings with the battery well charged, so nothing but what a test does acts."""

    state_of_charge_pct = 80.0
    battery_voltage_v = 15.6
    battery_current_a = 0.1
    solar_input_w = 12.0
    solar_array_current_a = 0.8
    bus_load_w = 15.5
