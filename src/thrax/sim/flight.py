"""The spacecraft and its Onboard Software built from a state, for the Live and Scenario forms."""

from datetime import datetime, timedelta

from thrax.sim.attitude import AttitudeFigures, adcs_figures
from thrax.sim.onboard.payload import ImagerFigures
from thrax.sim.onboard.software import (
    OnboardSoftware,
    SafeModeFigures,
    SbandFigures,
    ThermostatFigures,
)
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.thermal import ThermalFigures
from thrax.sim.true_position import OrbitSource
from thrax.spacecraft_model.figures import SpacecraftModel


def spacecraft_from(
    state: OnboardState, model: SpacecraftModel, true_position: OrbitSource
) -> Spacecraft:
    """Return the physics flying `true_position` from `state`, with the model's figures."""
    return Spacecraft(
        state,
        figures=PowerFigures.from_model(model.power),
        attitude=AttitudeFigures.from_model(model.attitude),
        thermal=ThermalFigures.from_model(model.thermal),
        true_position=true_position,
    )


def onboard_software_from(
    state: OnboardState, model: SpacecraftModel, *, live_mission_start: datetime
) -> OnboardSoftware:
    """Return the Onboard Software running from `state`, its uptime counted from the launch."""
    return OnboardSoftware(
        live_mission_start=live_mission_start,
        transmit_power_dbm=model.radio.transmit_power_dbm.value,
        safe_mode=SafeModeFigures(
            low_state_of_charge_pct=model.safe_mode.low_state_of_charge_pct.value,
            watchdog=timedelta(hours=model.safe_mode.watchdog_hours.value),
        ),
        clock_drift_s_per_day=model.onboard_clock.drift_s_per_day.value,
        adcs=adcs_figures(model.attitude),
        thermostat=ThermostatFigures(
            on_below_c=model.thermal.heater_on_below_c.value,
            off_above_c=model.thermal.heater_off_above_c.value,
        ),
        imager=imager_figures(model),
        sband=sband_figures(model),
        state=state.software,
    )


def imager_figures(model: SpacecraftModel) -> ImagerFigures:
    """Return the imager as the Onboard Software knows it: sizes in bytes, from MB and GB."""
    imager = model.imager
    return ImagerFigures(
        image_bytes_per_band=round(imager.image_mb_per_band.value * 1e6),
        bands=round(imager.bands.value),
        store_bytes=round(imager.payload_store_gb.value * 1e9),
    )


def sband_figures(model: SpacecraftModel) -> SbandFigures:
    """Return the S-band transmitter as the Onboard Software knows it."""
    return SbandFigures(timeout=timedelta(minutes=model.sband.timeout_minutes.value))
