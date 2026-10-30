"""BALKAN-2-SIM's power subsystem: an array facing +Z, a switched load, and one battery.

The model and what it leaves out are derived in `docs/notes/state-of-charge.md`, and the array's
angle to the Sun in `docs/notes/solar-input.md`.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from thrax.astro.eclipse import Eclipse
from thrax.spacecraft_model.figures import PowerModel

SECONDS_PER_HOUR = 3600


@dataclass(frozen=True)
class Loads:
    """What the Onboard Software has switched: the platform's safe mode draw and the transmitter."""

    platform_safe: bool
    transmitter_on: bool


NOMINAL = Loads(platform_safe=False, transmitter_on=True)


@dataclass(frozen=True)
class PowerFigures:
    """The published (or assumed) figures the model runs on, from the spacecraft model file."""

    solar_generation_w: float
    """With the Sun along +Z, the way the array's cells face."""
    platform_draw_w: float
    platform_draw_safe_mode_w: float
    transmitter_draw_w: float
    battery_capacity_wh: float
    cell_voltage_by_state_of_charge: tuple[float, ...]
    """Rested cell voltage at 0%, 10%, ... 100% State of charge."""
    cells_in_series: int

    def generation_w(self, sun_angle_rad: float) -> float:
        """Return the array's output in sunlight with the Sun at `sun_angle_rad` from +Z.

        It falls with the cosine of the angle, and is zero beyond 90°, where the cells face away.
        """
        return self.solar_generation_w * max(0.0, math.cos(sun_angle_rad))

    def load_w(self, loads: Loads) -> float:
        """Return the whole bus load: the platform's draw, and the transmitter's while it is on."""
        platform_w = self.platform_draw_safe_mode_w if loads.platform_safe else self.platform_draw_w
        return platform_w + (self.transmitter_draw_w if loads.transmitter_on else 0.0)

    @classmethod
    def from_model(cls, model: PowerModel) -> PowerFigures:
        """Take the power figures from the spacecraft model file, without their Provenance."""
        return cls(
            solar_generation_w=model.solar_generation.watts,
            platform_draw_w=model.platform_draw.watts,
            platform_draw_safe_mode_w=model.platform_draw_safe_mode.watts,
            transmitter_draw_w=model.transmitter_draw.watts,
            battery_capacity_wh=model.battery.capacity_wh,
            cell_voltage_by_state_of_charge=model.cell_voltage.volts_by_state_of_charge,
            cells_in_series=model.battery.cells_in_series,
        )


@dataclass(frozen=True)
class PowerReadings:
    """What the power subsystem's sensors read at one moment, in engineering units."""

    state_of_charge_pct: float
    battery_voltage_v: float
    battery_current_a: float
    """Positive while charging; zero when the battery is full and the surplus is shed."""
    solar_input_w: float
    solar_array_current_a: float
    bus_load_w: float


def advance(
    energy_wh: float,
    figures: PowerFigures,
    *,
    seconds: float,
    sunlit: bool,
    loads: Loads = NOMINAL,
    sun_angle_rad: float = 0.0,
) -> float:
    """Return the battery's energy after `seconds` sunlit or in eclipse, kept within 0 and full.

    The Sun stays at `sun_angle_rad` from +Z throughout.
    """
    generation_w = figures.generation_w(sun_angle_rad) if sunlit else 0.0
    change_wh = (generation_w - figures.load_w(loads)) * seconds / SECONDS_PER_HOUR
    return min(max(energy_wh + change_wh, 0.0), figures.battery_capacity_wh)


def advance_through(
    energy_wh: float,
    figures: PowerFigures,
    *,
    start: datetime,
    end: datetime,
    eclipses: Sequence[Eclipse],
    loads: Loads = NOMINAL,
    sun_angle_rad: float = 0.0,
) -> float:
    """Return the energy at `end`, applying the model across each sunlit and eclipse stretch.

    `eclipses` are those between `start` and `end`, in time order, as `find_eclipses` gives them.
    The Sun stays at `sun_angle_rad` from +Z throughout.
    """
    cursor = start
    for eclipse in eclipses:
        entry, exit_ = max(eclipse.entry, start), min(eclipse.exit, end)
        energy_wh = advance(
            energy_wh,
            figures,
            seconds=(entry - cursor).total_seconds(),
            sunlit=True,
            loads=loads,
            sun_angle_rad=sun_angle_rad,
        )
        energy_wh = advance(
            energy_wh,
            figures,
            seconds=(exit_ - entry).total_seconds(),
            sunlit=False,
            loads=loads,
        )
        cursor = exit_
    return advance(
        energy_wh,
        figures,
        seconds=(end - cursor).total_seconds(),
        sunlit=True,
        loads=loads,
        sun_angle_rad=sun_angle_rad,
    )


def battery_voltage(state_of_charge_pct: float, figures: PowerFigures) -> float:
    """Return the pack's rested voltage, interpolated linearly in the cell table's 10% steps."""
    table = figures.cell_voltage_by_state_of_charge
    position = min(max(state_of_charge_pct, 0.0), 100.0) / 10
    below = min(int(position), len(table) - 2)
    cell = table[below] + (table[below + 1] - table[below]) * (position - below)
    return cell * figures.cells_in_series


def readings(
    energy_wh: float,
    figures: PowerFigures,
    *,
    sunlit: bool,
    loads: Loads = NOMINAL,
    sun_angle_rad: float = 0.0,
) -> PowerReadings:
    """Return the sensor readings for a battery holding `energy_wh`, sunlit or in eclipse."""
    state_of_charge = 100 * energy_wh / figures.battery_capacity_wh
    voltage = battery_voltage(state_of_charge, figures)
    generation_w = figures.generation_w(sun_angle_rad) if sunlit else 0.0
    load_w = figures.load_w(loads)
    surplus_w = generation_w - load_w
    full = energy_wh >= figures.battery_capacity_wh
    return PowerReadings(
        state_of_charge_pct=state_of_charge,
        battery_voltage_v=voltage,
        battery_current_a=0.0 if full and surplus_w > 0 else surplus_w / voltage,
        solar_input_w=generation_w,
        solar_array_current_a=generation_w / voltage,
        bus_load_w=load_w,
    )
