"""The spacecraft model file (D10): the published figures BALKAN-2-SIM is modelled with."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from thrax.astro.link_budget import Transmitter

SPACECRAFT_MODEL_FILE = Path(__file__).with_name("spacecraft_model.yaml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(_Strict):
    """Where a figure was taken from; the URL is absent for a Thrax assumption."""

    name: str = Field(min_length=1)
    url: str | None = None


class Watts(_Strict):
    """A power figure in watts."""

    watts: float = Field(ge=0)
    source: Provenance


class Battery(_Strict):
    """The battery pack."""

    capacity_wh: float = Field(gt=0)
    cells_in_series: int = Field(ge=1)
    source: Provenance


class CellVoltage(_Strict):
    """The rested cell voltage at each 10% of State of charge, from 0% to 100%."""

    volts_by_state_of_charge: tuple[float, ...] = Field(min_length=11, max_length=11)
    source: Provenance


class PowerModel(_Strict):
    """The power subsystem's figures."""

    solar_generation: Watts
    platform_draw: Watts
    platform_draw_safe_mode: Watts
    transmitter_draw: Watts
    battery: Battery
    cell_voltage: CellVoltage


class Figure(_Strict):
    """One radio figure and its source."""

    value: float
    source: Provenance


class Radio(_Strict):
    """The UHF transceiver's figures, used by the Ground Station Emulator's link budgets."""

    frequency_mhz: Figure
    transmit_power_dbm: Figure
    data_rate_bps: Figure
    antenna_gain_dbi: Figure
    uplink_frequency_mhz: Figure
    uplink_data_rate_bps: Figure

    def transmitter(self) -> Transmitter:
        """Return the radio figures in the form the `astro` link budget takes."""
        return Transmitter(
            frequency_mhz=self.frequency_mhz.value,
            power_dbm=self.transmit_power_dbm.value,
            antenna_gain_dbi=self.antenna_gain_dbi.value,
            data_rate_bps=self.data_rate_bps.value,
        )


class SpacecraftReceiver(_Strict):
    """The spacecraft's UHF receiver, at the far end of the uplink."""

    antenna_gain_dbi: Figure
    system_noise_temperature_k: Figure


class SafeMode(_Strict):
    """What the Onboard Software enters safe mode by."""

    low_state_of_charge_pct: Figure
    watchdog_hours: Figure
    """Hours without a valid Command before the ground-contact watchdog fires."""


class OnboardClock(_Strict):
    """How the onboard computer's clock keeps time."""

    drift_s_per_day: Figure
    """Seconds it gains each day; positive runs fast."""


class SpacecraftModel(_Strict):
    """Every figure the Simulator and the Ground Station Emulator model BALKAN-2-SIM with."""

    power: PowerModel
    radio: Radio
    receiver: SpacecraftReceiver
    safe_mode: SafeMode
    onboard_clock: OnboardClock


def load_spacecraft_model(path: Path = SPACECRAFT_MODEL_FILE) -> SpacecraftModel:
    """Read and check the model file; raises pydantic's ValidationError naming a bad figure."""
    return SpacecraftModel.model_validate(yaml.safe_load(path.read_text()))
