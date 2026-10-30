import math
from datetime import timedelta

import pytest

from thrax.astro.eclipse import find_eclipses, shadow
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.sim.power import (
    NOMINAL,
    Loads,
    PowerFigures,
    advance,
    advance_through,
    battery_voltage,
    readings,
)
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET, RECORDED_EPOCH
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
ORBIT = Orbit(RECORDED_ELEMENT_SET)
HALF_FULL_WH = FIGURES.battery_capacity_wh / 2
RAD_S_PER_RPM = 2 * math.pi / 60


def test_the_figures_are_the_agreed_ones():
    assert FIGURES.solar_generation_w == 38.4
    assert FIGURES.load_w(NOMINAL) == pytest.approx(15.5)
    assert FIGURES.battery_capacity_wh == 99


@pytest.mark.parametrize(
    ("sun_angle_deg", "generation_w"), [(0, 38.4), (60, 19.2), (90, 0.0), (120, 0.0), (180, 0.0)]
)
def test_the_array_gives_the_cosine_of_the_suns_angle_to_plus_z(sun_angle_deg, generation_w):
    angle = math.radians(sun_angle_deg)

    assert FIGURES.generation_w(angle) == pytest.approx(generation_w, abs=1e-12)
    sunlit = readings(HALF_FULL_WH, FIGURES, sunlit=True, sun_angle_rad=angle)
    assert sunlit.solar_input_w == pytest.approx(generation_w, abs=1e-12)
    assert sunlit.solar_array_current_a == pytest.approx(generation_w / sunlit.battery_voltage_v)


def test_in_eclipse_the_array_gives_nothing_whatever_the_angle():
    for degrees in (0, 30, 60):
        reading = readings(HALF_FULL_WH, FIGURES, sunlit=False, sun_angle_rad=math.radians(degrees))
        assert reading.solar_input_w == 0


def test_an_hour_at_60_degrees_charges_by_half_the_array_less_the_load():
    after = advance(HALF_FULL_WH, FIGURES, seconds=3600, sunlit=True, sun_angle_rad=math.pi / 3)

    assert after - HALF_FULL_WH == pytest.approx(19.2 - 15.5)


def test_an_orbit_by_stretches_at_one_angle_lights_only_the_sunlit_stretch():
    start = RECORDED_EPOCH
    end = start + timedelta(minutes=95)
    eclipses = find_eclipses(ORBIT, start=start, end=end)
    sunlit_s = (end - start).total_seconds() - sum(
        (min(e.exit, end) - max(e.entry, start)).total_seconds() for e in eclipses
    )

    after = advance_through(
        HALF_FULL_WH,
        FIGURES,
        start=start,
        end=end,
        eclipses=eclipses,
        sun_angle_rad=math.pi / 3,
    )

    assert after - HALF_FULL_WH == pytest.approx((19.2 * sunlit_s - 15.5 * 95 * 60) / 3600)


def test_a_second_in_sunlight_charges_by_the_surplus():
    after = advance(HALF_FULL_WH, FIGURES, seconds=1, sunlit=True)

    assert after - HALF_FULL_WH == pytest.approx((38.4 - 15.5) / 3600)


def test_a_second_in_eclipse_drains_by_the_load():
    after = advance(HALF_FULL_WH, FIGURES, seconds=1, sunlit=False)

    assert HALF_FULL_WH - after == pytest.approx(15.5 / 3600)


def test_a_full_battery_in_sunlight_stays_full_and_sheds_the_surplus():
    full = FIGURES.battery_capacity_wh

    after = advance(full, FIGURES, seconds=600, sunlit=True)

    assert after == full
    assert readings(after, FIGURES, sunlit=True).battery_current_a == 0
    assert readings(after, FIGURES, sunlit=True).state_of_charge_pct == 100


def test_the_battery_never_goes_below_empty():
    assert advance(0.1, FIGURES, seconds=3600, sunlit=False) == 0


@pytest.mark.parametrize(("state_of_charge", "cell_volts"), [(0, 3.264), (50, 3.669), (100, 4.176)])
def test_the_voltage_is_four_cells_from_the_table(state_of_charge, cell_volts):
    assert battery_voltage(state_of_charge, FIGURES) == pytest.approx(4 * cell_volts)


def test_the_voltage_between_steps_is_interpolated():
    assert battery_voltage(45, FIGURES) == pytest.approx(4 * (3.632 + 3.669) / 2)


def test_in_eclipse_the_battery_carries_the_whole_load():
    reading = readings(HALF_FULL_WH, FIGURES, sunlit=False)

    assert reading.solar_input_w == 0
    assert reading.battery_current_a == pytest.approx(-15.5 / reading.battery_voltage_v)


def test_one_real_eclipse_drains_the_load_times_its_length():
    eclipse = find_eclipses(ORBIT, start=RECORDED_EPOCH, end=RECORDED_EPOCH + timedelta(hours=3))[1]
    length_s = (eclipse.exit - eclipse.entry).total_seconds()

    after = advance_through(
        HALF_FULL_WH, FIGURES, start=eclipse.entry, end=eclipse.exit, eclipses=[eclipse]
    )

    drop_pct = 100 * (HALF_FULL_WH - after) / FIGURES.battery_capacity_wh
    assert drop_pct == pytest.approx(100 * 15.5 * length_s / 3600 / 99)
    assert 9.0 < drop_pct < 9.4


def test_ten_hours_by_stretches_matches_stepping_second_by_second():
    start = RECORDED_EPOCH
    end = start + timedelta(hours=10)
    energy = 0.6 * FIGURES.battery_capacity_wh

    by_stretches = advance_through(
        energy, FIGURES, start=start, end=end, eclipses=find_eclipses(ORBIT, start=start, end=end)
    )
    by_seconds = energy
    for second in range(int((end - start).total_seconds())):
        # Each second takes the light at its middle.
        middle = start + timedelta(seconds=second + 0.5)
        sunlit = not shadow(ORBIT.state_at(middle).position_km, sun_position(middle)).in_eclipse
        by_seconds = advance(by_seconds, FIGURES, seconds=1, sunlit=sunlit)

    assert 100 * abs(by_stretches - by_seconds) / FIGURES.battery_capacity_wh < 0.01


def test_the_load_follows_the_safe_mode_draw_and_the_transmitter():
    def load(platform_safe: bool, transmitter_on: bool) -> float:
        return FIGURES.load_w(Loads(platform_safe=platform_safe, transmitter_on=transmitter_on))

    assert (load(False, True), load(True, True)) == pytest.approx((15.5, 11.5))
    # At rest, the platform of milestone 2 and the safe mode platform of milestone 3.
    assert (load(False, False), load(True, False)) == pytest.approx((10.0, 6.0))


def test_each_subsystem_draws_its_own_load_and_the_bus_load_is_their_sum():
    loads = Loads(
        platform_safe=False,
        transmitter_on=True,
        heater_on=True,
        wheel_speed_rad_s=(2000 * RAD_S_PER_RPM, -1000 * RAD_S_PER_RPM, 500 * RAD_S_PER_RPM),
        dipole_am2=(0.2, 0.0, -0.1),
    )

    subsystems = FIGURES.subsystem_loads(loads)

    assert subsystems.onboard_computer_w == pytest.approx(0.4)
    assert subsystems.adcs_w == pytest.approx(0.5 + 0.1 * 3.5 + 0.5 * 2)
    assert subsystems.uhf_radio_w == pytest.approx(1.2 + 5.5)
    assert subsystems.heater_w == pytest.approx(1.0)
    assert subsystems.rest_of_platform_w == pytest.approx(7.9)
    assert subsystems.bus_load_w == pytest.approx(0.4 + 1.85 + 6.7 + 1.0 + 7.9)
    reading = readings(HALF_FULL_WH, FIGURES, sunlit=False, loads=loads)
    assert (
        reading.onboard_computer_load_w,
        reading.adcs_load_w,
        reading.uhf_radio_load_w,
        reading.heater_load_w,
        reading.bus_load_w,
    ) == pytest.approx((0.4, 1.85, 6.7, 1.0, 17.85))


def test_safe_mode_sheds_the_rest_of_the_platform_and_nothing_else():
    safe = FIGURES.subsystem_loads(Loads(platform_safe=True, transmitter_on=False))

    assert safe.rest_of_platform_w == pytest.approx(3.9)
    assert (safe.onboard_computer_w, safe.adcs_w, safe.uhf_radio_w, safe.heater_w) == (
        pytest.approx((0.4, 0.5, 1.2, 0.0))
    )


def test_readings_give_safe_modes_bus_load():
    safe = Loads(platform_safe=True, transmitter_on=True)

    assert readings(HALF_FULL_WH, FIGURES, sunlit=False, loads=safe).bus_load_w == pytest.approx(
        11.5
    )


# The orbit of docs/notes/power-budget.md: the eclipse from 23:25:33.2 UTC on 2026-10-27, then
# the sunlight until the next entry, with a 10-minute Transmit window in the sunlight.
ECLIPSE_S = 2123.7
SUNLIT_S = 3559.0
WINDOW_S = 600.0
OFF = Loads(platform_safe=False, transmitter_on=False)


def one_orbit(energy_wh: float, *, window: bool) -> float:
    """Work one orbit from the eclipse entry: the transmitter always on, or only in the window."""
    quiet = OFF if window else NOMINAL
    energy_wh = advance(energy_wh, FIGURES, seconds=ECLIPSE_S, sunlit=False, loads=quiet)
    energy_wh = advance(energy_wh, FIGURES, seconds=WINDOW_S, sunlit=True, loads=NOMINAL)
    return advance(energy_wh, FIGURES, seconds=SUNLIT_S - WINDOW_S, sunlit=True, loads=quiet)


def test_a_transmit_window_saves_the_transmitter_draw_for_the_rest_of_the_orbit():
    start_wh = 0.5 * FIGURES.battery_capacity_wh

    always_on = one_orbit(start_wh, window=False)
    with_window = one_orbit(start_wh, window=True)

    off_s = ECLIPSE_S + SUNLIT_S - WINDOW_S
    assert with_window - always_on == pytest.approx(5.5 * off_s / 3600)
    # The note's answers, from 50% at the entry.
    assert 100 * always_on / 99 == pytest.approx(63.63, abs=0.005)
    assert 100 * with_window / 99 == pytest.approx(71.48, abs=0.005)
