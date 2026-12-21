"""The spacecraft model files (D10): the published figures each model flies with."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from thrax.astro.link_budget import Transmitter

type ModelName = Literal["3U", "6U", "8U", "16U"]
"""A spacecraft model Thrax has figures for; every spacecraft flies one."""

MODEL_FILES: dict[ModelName, Path] = {
    "3U": Path(__file__).with_name("spacecraft_model_3u.yaml"),
    "6U": Path(__file__).with_name("spacecraft_model.yaml"),
    "8U": Path(__file__).with_name("spacecraft_model_8u.yaml"),
    "16U": Path(__file__).with_name("spacecraft_model_16u.yaml"),
}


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
    onboard_computer_draw: Watts
    uhf_radio_draw: Watts
    transmitter_draw: Watts
    adcs_draw: Watts
    wheel_draw_per_1000_rpm: Watts
    magnetorquer_draw: Watts
    heater_draw: Watts
    rest_of_platform_draw: Watts
    rest_of_platform_draw_safe_mode: Watts
    imager_capturing_draw: Watts
    """On top of the imager's idle draw, which is inside the rest of the platform."""
    sband_transmitter_draw: Watts
    """On top of the S-band transmitter's idle draw, which is inside the rest of the platform."""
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


class Body(_Strict):
    """The body's outside size in mm, X by Y by Z, and its mass."""

    size_mm: tuple[float, float, float]
    mass_kg: float = Field(gt=0)
    source: Provenance


class Wings(_Strict):
    """The two deployed solar wings, one either side of the body on the array face, both alike."""

    width_mm: float = Field(gt=0)
    """Away from the body."""
    length_mm: float = Field(gt=0)
    """Along the body's long axis."""
    source: Provenance


class Axes(_Strict):
    """A figure for each body axis, X, Y and Z."""

    value: tuple[float, float, float]
    source: Provenance


class ReactionWheels(_Strict):
    """The three reaction wheels, one along each body axis, all alike."""

    momentum_nms: float = Field(gt=0)
    """The momentum each holds at its top speed."""
    speed_rpm: float = Field(gt=0)
    torque_nm: float = Field(gt=0)
    source: Provenance


class AttitudeModel(_Strict):
    """The body, its actuators, the disturbance on it, and the ADCS's thresholds."""

    body: Body
    inertia_kg_m2: Axes
    """The principal moments of inertia; the body axes are taken as the principal axes."""
    reaction_wheels: ReactionWheels
    magnetorquer_dipole_am2: Figure
    """Each of the three magnetorquers' largest dipole, one along each body axis."""
    disturbance_torque_nm: Figure
    """A constant torque about each body axis."""
    detumble_above_deg_per_s: Figure
    detumble_until_deg_per_s: Figure
    first_start_rate_deg_per_s: Figure
    dump_above_pct: Figure
    dump_until_pct: Figure
    unresponsive_wheel_below_rpm: Figure
    unresponsive_wheel_after_s: Figure


class ThermalNode(_Strict):
    """One lumped thermal node: its heat capacity, its faces to space, its path to the structure."""

    mass_kg: float = Field(gt=0)
    specific_heat_j_per_kg_k: float = Field(gt=0)
    conductance_w_per_k: float = Field(default=0.0, ge=0)
    """To the structure; zero for the structure itself."""
    area_m2: float = Field(default=0.0, ge=0)
    """Facing space, on each side for the array; zero for a node inside."""
    absorptivity: float = Field(default=0.0, ge=0, le=1)
    emissivity: float = Field(default=0.0, ge=0, le=1)
    source: Provenance


class ThermalModel(_Strict):
    """The four thermal nodes, the light and heat around the Earth, and where they start."""

    solar_array: ThermalNode
    structure: ThermalNode
    battery: ThermalNode
    onboard_computer: ThermalNode
    solar_constant_w_m2: Figure
    albedo: Figure
    """The share of sunlight the Earth reflects."""
    earth_infrared_w_m2: Figure
    starting_temperature_c: Figure
    """Every node's temperature on a first start."""
    heater_on_below_c: Figure
    """In AUTO the thermostat switches the battery heater on below this, and off above the next."""
    heater_off_above_c: Figure


class ImagerModel(_Strict):
    """The pushbroom imager on -Z, and the Payload Store it keeps its Images in."""

    focal_length_mm: Figure
    pixel_pitch_um: Figure
    pixels_across: Figure
    """Across track: the swath is this many pixels' footprints wide."""
    bands: Figure
    image_mb_per_band: Figure
    """One square scene of one band; an Image of every band is this times the bands."""
    payload_store_gb: Figure
    off_nadir_limit_deg: Figure
    """Imaging Opportunities are predicted inside it; an Image taken beyond it is flagged."""


class SbandModel(_Strict):
    """The S-band transmitter and the losses along its link, shared by every S-band station."""

    frequency_mhz: Figure
    data_rate_bps: Figure
    transmit_power_dbm: Figure
    antenna_gain_dbi: Figure
    """The patch's gain along -Z, its boresight."""
    beamwidth_deg: Figure
    """The patch's half-power beamwidth: 3 dB down at half this off boresight."""
    timeout_minutes: Figure
    polarisation_loss_db: Figure
    atmospheric_loss_db: Figure
    pointing_and_cable_loss_db: Figure
    required_eb_n0_db: Figure
    implementation_loss_db: Figure


class SpacecraftModel(_Strict):
    """Every figure the Simulator and the Ground Station Emulator model a spacecraft with."""

    power: PowerModel
    radio: Radio
    receiver: SpacecraftReceiver
    safe_mode: SafeMode
    onboard_clock: OnboardClock
    wings: Wings
    attitude: AttitudeModel
    thermal: ThermalModel
    imager: ImagerModel
    sband: SbandModel


def load_spacecraft_model(name: ModelName = "6U") -> SpacecraftModel:
    """Read and check a model's file; raises pydantic's ValidationError naming a bad figure."""
    return SpacecraftModel.model_validate(yaml.safe_load(MODEL_FILES[name].read_text()))
