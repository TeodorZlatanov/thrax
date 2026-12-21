"""An Onboard Software for tests, with the model file's safe mode and ADCS figures."""

import math
from datetime import UTC, datetime, timedelta

from thrax.pointing.rotation import Vec3
from thrax.sim.attitude import AttitudeFigures, adcs_figures, tumbling
from thrax.sim.flight import imager_figures, sband_figures
from thrax.sim.onboard.software import (
    OnboardSoftware,
    SafeModeFigures,
    SoftwareState,
    ThermostatFigures,
)
from thrax.sim.thermal import Temperatures, ThermalFigures
from thrax.spacecraft_model.figures import load_spacecraft_model

LIVE_MISSION_START = datetime(2026, 5, 3, tzinfo=UTC)
SAFE_MODE = SafeModeFigures(low_state_of_charge_pct=20.0, watchdog=timedelta(hours=48))
ATTITUDE_MODEL = load_spacecraft_model().attitude
ADCS = adcs_figures(ATTITUDE_MODEL)
ATTITUDE = AttitudeFigures.from_model(ATTITUDE_MODEL)
TUMBLING = tumbling(math.radians(5))
"""The first start's attitude."""
THERMAL_MODEL = load_spacecraft_model().thermal
THERMAL = ThermalFigures.from_model(THERMAL_MODEL)
COLD = Temperatures.all_at(THERMAL_MODEL.starting_temperature_c.value)
"""The first start's temperatures."""
IMAGER = imager_figures(load_spacecraft_model())
SBAND = sband_figures(load_spacecraft_model())
THERMOSTAT = ThermostatFigures(
    on_below_c=THERMAL_MODEL.heater_on_below_c.value,
    off_above_c=THERMAL_MODEL.heater_off_above_c.value,
)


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
        adcs=ADCS,
        thermostat=THERMOSTAT,
        imager=IMAGER,
        sband=SBAND,
        state=state,
    )


class AtRest:
    """Readings of a body at rest, wheels still, nothing acting, with nothing to turn for.

    The Sun is on the horizon beside the track, so the arrays face it and the imager looks down
    along the track at once.

    Its loads are the subsystems' at rest, with the transmitter on, and it is at room temperature.
    """

    body_rate_rad_s = (0.0, 0.0, 0.0)
    magnetic_field_t = (2e-5, 0.0, 0.0)
    sun_direction = (0.0, 1.0, 0.0)
    nadir_direction = (0.0, 0.0, -1.0)
    velocity_direction = (1.0, 0.0, 0.0)
    orbit_rate_rad_s = 0.0011
    quaternion = (1.0, 0.0, 0.0, 0.0)
    wheel_speed_rad_s = (0.0, 0.0, 0.0)
    battery_temperature_c = 20.0
    onboard_computer_temperature_c = 20.0
    solar_array_temperature_c = 20.0
    structure_temperature_c = 20.0
    onboard_computer_load_w = 0.4
    adcs_load_w = 0.5
    uhf_radio_load_w = 6.7
    heater_load_w = 0.0
    imager_sight = None
    sband_load_w = 0.0
    position_km: Vec3 | None = None
    velocity_km_per_s: Vec3 | None = None
    sidereal_angle_rad = 0.0


class Charged(AtRest):
    """Sensor readings with the battery well charged, so nothing but what a test does acts."""

    state_of_charge_pct = 80.0
    battery_voltage_v = 15.6
    battery_current_a = 0.1
    solar_input_w = 12.0
    solar_array_current_a = 0.8
    bus_load_w = 15.5
