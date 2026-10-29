"""The spacecraft model file (D10): the published figures BALKAN-2-SIM is simulated with."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from thrax.sim.power import PowerFigures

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
    transmitter_draw: Watts
    battery: Battery
    cell_voltage: CellVoltage

    def figures(self) -> PowerFigures:
        """Return the figures in the form the power model takes."""
        return PowerFigures(
            solar_generation_w=self.solar_generation.watts,
            platform_draw_w=self.platform_draw.watts,
            transmitter_draw_w=self.transmitter_draw.watts,
            battery_capacity_wh=self.battery.capacity_wh,
            cell_voltage_by_state_of_charge=self.cell_voltage.volts_by_state_of_charge,
            cells_in_series=self.battery.cells_in_series,
        )


class Figure(_Strict):
    """One radio figure and its source."""

    value: float
    source: Provenance


class Radio(_Strict):
    """The UHF downlink's figures, used by the Ground Station Emulator's link budget."""

    frequency_mhz: Figure
    transmit_power_dbm: Figure
    data_rate_bps: Figure
    antenna_gain_dbi: Figure


class SpacecraftModel(_Strict):
    """Every figure the Simulator models BALKAN-2-SIM with."""

    power: PowerModel
    radio: Radio


def load_spacecraft_model(path: Path = SPACECRAFT_MODEL_FILE) -> SpacecraftModel:
    """Read and check the model file; raises pydantic's ValidationError naming a bad figure."""
    return SpacecraftModel.model_validate(yaml.safe_load(path.read_text()))
