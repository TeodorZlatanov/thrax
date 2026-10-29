import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import find_eclipses
from thrax.astro.propagation import Orbit
from thrax.sim.app import create_app
from thrax.sim.power import PowerFigures, advance_through
from thrax.sim.tests.recorded_orbit import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    store_recorded_element_set,
)
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
ORBIT = Orbit(RECORDED_ELEMENT_SET)
NOW = RECORDED_EPOCH + timedelta(hours=1)


@pytest.fixture
def folders(tmp_path):
    state, orbit_data = tmp_path / "sim-state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    return state, orbit_data


def run_simulator(folders, now):
    state, orbit_data = folders
    return TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now))


def saved_energy(folders) -> float:
    return json.loads((folders[0] / "onboard-state.json").read_text())["energy_wh"]


def test_without_an_element_set_there_is_no_position(folders):
    with run_simulator(folders, NOW) as client:
        answer = client.get("/position").json()

    assert answer["kind"] == "no_orbit_data"


def test_the_position_and_velocity_are_the_newest_element_set_propagated_to_now(folders):
    store_recorded_element_set(folders[1])

    with run_simulator(folders, NOW) as client:
        answer = client.get("/position").json()

    expected = ORBIT.state_at(NOW)
    position, velocity = expected.position_km, expected.velocity_km_per_s
    assert answer["kind"] == "position"
    assert answer["teme_km"] == pytest.approx([position.x, position.y, position.z])
    assert answer["teme_km_per_s"] == pytest.approx([velocity.x, velocity.y, velocity.z])


def test_the_battery_starts_full_and_its_state_is_saved(folders):
    store_recorded_element_set(folders[1])

    with run_simulator(folders, NOW):
        pass

    assert saved_energy(folders) == FIGURES.battery_capacity_wh


def test_after_ten_hours_off_the_battery_is_where_the_eclipses_left_it(folders):
    store_recorded_element_set(folders[1])
    (folders[0] / "onboard-state.json").write_text(
        json.dumps({"energy_wh": 60.0, "at": NOW.isoformat(), "frames_sent": 7, "packets_sent": 7})
    )
    later = NOW + timedelta(hours=10)

    with run_simulator(folders, later):
        pass

    expected = advance_through(
        60.0, FIGURES, start=NOW, end=later, eclipses=find_eclipses(ORBIT, start=NOW, end=later)
    )
    assert saved_energy(folders) == pytest.approx(expected)
    assert saved_energy(folders) != 60.0


def test_without_an_element_set_the_battery_holds(folders):
    (folders[0] / "onboard-state.json").write_text(
        json.dumps({"energy_wh": 60.0, "at": NOW.isoformat(), "frames_sent": 0, "packets_sent": 0})
    )

    with run_simulator(folders, NOW + timedelta(hours=10)):
        pass

    assert saved_energy(folders) == 60.0
