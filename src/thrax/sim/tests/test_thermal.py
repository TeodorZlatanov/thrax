"""The thermal model on its own, and the temperatures through the Downlink's tick and a restart."""

import json
import math
from dataclasses import replace
from datetime import timedelta

import numpy as np
import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import ARRAYS_AXIS, IMAGER_AXIS, AdcsMode
from thrax.pointing.rotation import scale
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.flight import FIGURES, NOW, ORBIT_S, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE, COLD, THERMAL, TUMBLING, onboard_software
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.thermal import (
    KELVIN,
    STEFAN_BOLTZMANN,
    Heating,
    Surroundings,
    Temperatures,
    heat_flows,
    plate_view_factor,
    step,
)
from thrax.sim.true_position import TruePosition

ARRAY = THERMAL.solar_array
SUN = THERMAL.solar_constant_w_m2
FACING_THE_SUN = Surroundings(sun_direction=ARRAYS_AXIS, sunlit=True, nadir_direction=None)
NO_POWER = Heating(solar_input_w=0.0, onboard_computer_w=0.0, heater_w=0.0, rest_w=0.0)
# The array alone: no path to the structure.
LONE_ARRAY = replace(THERMAL, solar_array=replace(ARRAY, conductance_w_per_k=0.0))


def settled_array_c(surroundings: Surroundings, heating: Heating = NO_POWER) -> float:
    temperatures = Temperatures()
    for _ in range(2000):
        temperatures = step(temperatures, LONE_ARRAY, surroundings, heating, seconds=10)
    return temperatures.solar_array_c


def test_a_lone_array_facing_the_sun_settles_at_the_hand_equilibrium():
    hand_k = (ARRAY.absorptivity * SUN / (2 * ARRAY.emissivity * STEFAN_BOLTZMANN)) ** 0.25

    assert settled_array_c(FACING_THE_SUN) + KELVIN == pytest.approx(hand_k, abs=0.1)
    assert hand_k - KELVIN == pytest.approx(63.6, abs=0.1)


def test_the_power_the_array_delivers_leaves_it_cooler():
    delivered = replace(NO_POWER, solar_input_w=FIGURES.solar_generation_w)
    absorbed_w = ARRAY.absorptivity * SUN * ARRAY.area_m2
    hand_k = (
        (absorbed_w - FIGURES.solar_generation_w)
        / (2 * ARRAY.area_m2 * ARRAY.emissivity * STEFAN_BOLTZMANN)
    ) ** 0.25

    assert settled_array_c(FACING_THE_SUN, delivered) + KELVIN == pytest.approx(hand_k, abs=0.1)
    assert hand_k - KELVIN == pytest.approx(36.8, abs=0.1)


def test_in_eclipse_the_array_cools_toward_the_earths_infrared_equilibrium():
    ratio = 6378.137 / 6890
    eclipse = Surroundings(
        sun_direction=ARRAYS_AXIS,
        sunlit=False,
        nadir_direction=scale(ARRAYS_AXIS, -1),
        earth_ratio=ratio,
    )
    hand_k = (THERMAL.earth_infrared_w_m2 * ratio**2 / (2 * STEFAN_BOLTZMANN)) ** 0.25

    assert settled_array_c(eclipse) + KELVIN == pytest.approx(hand_k, abs=0.1)


EARTH_RADIUS_KM = 6378.137


def view_factor(tilt_deg: float, height_km: float) -> float:
    """The model's view factor of a face whose normal is `tilt_deg` from straight down."""
    tilt = math.radians(tilt_deg)
    surroundings = Surroundings(
        sun_direction=(0.0, 0.0, 1.0),
        sunlit=False,
        nadir_direction=(0.0, 0.0, -1.0),
        earth_ratio=EARTH_RADIUS_KM / (EARTH_RADIUS_KM + height_km),
    )
    return plate_view_factor((math.sin(tilt), 0.0, -math.cos(tilt)), surroundings)


def earths_disc_piece_by_piece(tilt_deg: float, height_km: float) -> float:
    """The view factor added up over the Earth's disc: each piece by its cosine to the face."""
    pieces = 400
    radius = math.asin(EARTH_RADIUS_KM / (EARTH_RADIUS_KM + height_km))
    from_nadir = (radius * (np.arange(pieces) + 0.5) / pieces)[:, None]
    around = 2 * math.pi * (np.arange(pieces) + 0.5) / pieces
    tilt = math.radians(tilt_deg)
    cosine = math.cos(tilt) * np.cos(from_nadir) + math.sin(tilt) * np.sin(from_nadir) * np.cos(
        around
    )
    piece_sr = np.sin(from_nadir) * (radius / pieces) * (2 * math.pi / pieces)
    return float((np.maximum(cosine, 0.0) * piece_sr).sum() / math.pi)


@pytest.mark.parametrize("height_km", [400, 507, 700])
@pytest.mark.parametrize("tilt_deg", range(0, 181, 15))
def test_a_tilted_face_sees_what_the_earths_disc_adds_up_to(tilt_deg, height_km):
    assert view_factor(tilt_deg, height_km) == pytest.approx(
        earths_disc_piece_by_piece(tilt_deg, height_km), abs=0.001
    )


def test_the_earth_still_fills_a_quarter_of_an_edge_on_faces_view():
    assert view_factor(90, 507) == pytest.approx(0.27, abs=0.005)


@pytest.mark.parametrize("tilt_deg", [0, 10, 20])
def test_with_the_whole_earth_in_front_the_view_falls_by_the_cosine(tilt_deg):
    # At 507 km the Earth's edge is 67.9° from straight down, so past 22.1° a face loses some.
    whole = (EARTH_RADIUS_KM / (EARTH_RADIUS_KM + 507)) ** 2

    assert view_factor(tilt_deg, 507) == pytest.approx(
        whole * math.cos(math.radians(tilt_deg)), abs=1e-12
    )


@pytest.mark.parametrize("tilt_deg", range(0, 181, 15))
def test_the_two_faces_together_never_see_more_than_the_whole_earth(tilt_deg):
    whole = view_factor(0, 507)

    assert view_factor(tilt_deg, 507) + view_factor(180 - tilt_deg, 507) <= whole + 1e-12


def test_the_sun_heats_each_face_by_its_cosine():
    dark = replace(ARRAY, emissivity=0.0)
    figures = replace(LONE_ARRAY, solar_array=dark)

    def absorbed(sun_direction) -> float:
        lit = Surroundings(sun_direction=sun_direction, sunlit=True, nadir_direction=None)
        return heat_flows(Temperatures(), figures, lit, NO_POWER).solar_array_w

    full = absorbed(ARRAYS_AXIS)
    sixty = math.radians(60)
    assert full == pytest.approx(ARRAY.absorptivity * SUN * ARRAY.area_m2)
    assert absorbed((math.sin(sixty), math.cos(sixty), 0.0)) == pytest.approx(full / 2)
    assert absorbed(scale(ARRAYS_AXIS, -1)) == pytest.approx(full)
    assert absorbed(IMAGER_AXIS) == pytest.approx(0.0, abs=1e-12)


def test_conduction_moves_heat_between_nodes_and_keeps_it():
    insulated = replace(
        THERMAL,
        solar_array=replace(ARRAY, emissivity=0.0),
        structure=replace(THERMAL.structure, emissivity=0.0),
    )
    dark = Surroundings(sun_direction=(0.0, 0.0, 1.0), sunlit=False, nadir_direction=None)
    before = Temperatures(solar_array_c=40, structure_c=0, battery_c=20, onboard_computer_c=-10)

    after = step(before, insulated, dark, NO_POWER, seconds=10)

    def heat(t: Temperatures) -> float:
        return (
            t.solar_array_c * insulated.solar_array.heat_capacity_j_per_k
            + t.structure_c * insulated.structure.heat_capacity_j_per_k
            + t.battery_c * insulated.battery.heat_capacity_j_per_k
            + t.onboard_computer_c * insulated.onboard_computer.heat_capacity_j_per_k
        )

    assert heat(after) == pytest.approx(heat(before))
    assert after.solar_array_c < 40
    assert after.onboard_computer_c > -10


def steady(folder, mode: AdcsMode) -> Temperatures:
    """The temperatures at NOW after two days settled in `mode`, through the catch-up."""
    folder.mkdir()
    store_recorded_element_set(folder)
    start = NOW - timedelta(days=2)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=start, frames_sent=0, packets_sent=0, temperatures=COLD),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    catch_up(spacecraft, onboard_software(SoftwareState(adcs_mode=mode)), NOW)
    return spacecraft.state.temperatures


def test_over_an_orbit_the_array_swings_with_the_eclipse_and_the_battery_holds(tmp_path):
    flight = Flight(
        tmp_path / "flight",
        pointed(AdcsMode.SUN),
        SoftwareState(),
        temperatures=steady(tmp_path / "steady", AdcsMode.SUN),
    )

    seen = []
    for _ in range(ORBIT_S // 60):
        flight.fly(60)
        lit = flight.spacecraft.power_readings().solar_input_w > 0
        seen.append((lit, flight.spacecraft.state.temperatures))

    array = [t.solar_array_c for _, t in seen]
    battery = [t.battery_c for _, t in seen]
    assert min(array) == pytest.approx(-50.8, abs=0.5)
    assert max(array) == pytest.approx(65.8, abs=0.5)
    # Measured: the battery from 10.4 to 12.2 °C.
    # Coldest as the eclipse ends; the first sunlit minute is the one after it.
    eclipsed = [t.solar_array_c for lit, t in seen if not lit]
    assert min(eclipsed) == pytest.approx(min(array), abs=10)
    assert sum(eclipsed) / len(eclipsed) < sum(array) / len(array)
    assert max(battery) - min(battery) < 3
    assert 5 < min(battery) < 15


def test_in_nadir_the_arrays_stay_cooler_by_day_than_in_sun_and_as_cold_by_night(tmp_path):
    flight = Flight(
        tmp_path / "flight",
        pointed(AdcsMode.NADIR),
        SoftwareState(adcs_mode=AdcsMode.NADIR),
        temperatures=steady(tmp_path / "steady", AdcsMode.NADIR),
    )

    array = []
    for _ in range(ORBIT_S // 60):
        flight.fly(60)
        array.append(flight.spacecraft.state.temperatures.solar_array_c)

    assert min(array) == pytest.approx(-56.8, abs=0.5)
    assert max(array) == pytest.approx(41.4, abs=0.5)


def test_an_orbit_caught_up_ends_near_an_orbit_at_one_second_steps(tmp_path):
    start = steady(tmp_path / "steady", AdcsMode.SUN)
    flight = Flight(tmp_path / "flight", pointed(AdcsMode.SUN), SoftwareState(), temperatures=start)
    flight.fly(ORBIT_S)

    folder = tmp_path / "caught-up"
    folder.mkdir()
    store_recorded_element_set(folder)
    spacecraft = Spacecraft(
        OnboardState(
            energy_wh=80.0,
            at=NOW,
            frames_sent=0,
            packets_sent=0,
            attitude=pointed(AdcsMode.SUN),
            temperatures=start,
        ),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    catch_up(spacecraft, onboard_software(SoftwareState()), NOW + timedelta(seconds=ORBIT_S))

    flown, caught = flight.spacecraft.state.temperatures, spacecraft.state.temperatures
    # Measured: 0.06 K apart for the array, 0.02 K for the structure, 0.003 K for the battery.
    assert caught.solar_array_c == pytest.approx(flown.solar_array_c, abs=0.2)
    assert caught.structure_c == pytest.approx(flown.structure_c, abs=0.1)
    assert caught.battery_c == pytest.approx(flown.battery_c, abs=0.02)


def test_the_temperatures_are_saved_and_loaded_unchanged(tmp_path):
    temperatures = Temperatures(
        solar_array_c=-41.25, structure_c=3.5, battery_c=6.125, onboard_computer_c=7.0
    )
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(
            energy_wh=50.0, at=NOW, frames_sent=0, packets_sent=0, temperatures=temperatures
        )
    )

    loaded = store.load_or_start_full(
        NOW, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )
    assert loaded.temperatures == temperatures


def test_a_stage_13_state_file_and_a_first_start_begin_at_minus_5(tmp_path):
    store = OnboardStateStore(tmp_path)
    fresh = store.load_or_start_full(
        NOW, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )
    store.save(OnboardState(energy_wh=50.0, at=NOW, frames_sent=0, packets_sent=0))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["temperatures"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    upgraded = store.load_or_start_full(
        NOW, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert fresh.temperatures == upgraded.temperatures == Temperatures.all_at(-5.0)


def test_readings_carry_the_temperatures(tmp_path):
    flight = Flight(tmp_path, AttitudeState(), SoftwareState(), temperatures=COLD)

    flight.fly(1)

    assert flight.spacecraft.readings().temperatures == flight.spacecraft.state.temperatures
