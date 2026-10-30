"""The attitude and the ADCS mode through a restart: the state file and the catch-up."""

import json
import math
from datetime import timedelta

import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.adcs import AdcsMode, pointing_error_rad
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.rotation import cross, norm
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.onboard import ATTITUDE, TUMBLING, onboard_software
from thrax.sim.tests.recorded_orbit import RECORDED_EPOCH, store_recorded_element_set
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
START = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
TURNED = AttitudeState(
    quaternion=(0.5, 0.5, -0.5, 0.5),
    body_rate_rad_s=(0.001, -0.002, 0.003),
    wheel_speed_rad_s=(120.5, -33.25, 400.0),
)


def test_the_attitude_and_the_adcs_mode_are_saved_and_loaded_unchanged(tmp_path):
    software = SoftwareState(adcs_mode=AdcsMode.NADIR, momentum_dumping=True)
    store = OnboardStateStore(tmp_path)
    saved = OnboardState(
        energy_wh=50.0,
        at=START,
        frames_sent=0,
        packets_sent=0,
        software=software,
        attitude=TURNED,
    )

    store.save(saved)
    loaded = store.load_or_start_full(START, full_energy_wh=99.0, first_attitude=TUMBLING)

    assert loaded.attitude == TURNED
    assert (loaded.software.adcs_mode, loaded.software.momentum_dumping) == (AdcsMode.NADIR, True)


def test_a_stage_11_state_file_starts_tumbling_in_detumble(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=START, frames_sent=0, packets_sent=0))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["attitude"]
    del saved["software"]["adcs_mode"]
    del saved["software"]["momentum_dumping"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(START, full_energy_wh=99.0, first_attitude=TUMBLING)

    assert loaded.attitude == TUMBLING
    assert math.degrees(norm(loaded.attitude.body_rate_rad_s)) == pytest.approx(5)
    assert loaded.attitude.wheel_speed_rad_s == (0.0, 0.0, 0.0)
    assert loaded.software.adcs_mode is AdcsMode.DETUMBLE


def test_a_fresh_spacecraft_starts_tumbling_in_detumble(tmp_path):
    loaded = OnboardStateStore(tmp_path).load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING
    )

    assert loaded.attitude == TUMBLING
    assert loaded.software.adcs_mode is AdcsMode.DETUMBLE


def caught_up(folder, attitude: AttitudeState, mode: AdcsMode, *, hours: float):
    store_recorded_element_set(folder)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=START, frames_sent=0, packets_sent=0, attitude=attitude),
        figures=FIGURES,
        attitude=ATTITUDE,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    software = onboard_software(SoftwareState(adcs_mode=mode))
    catch_up(spacecraft, software, START + timedelta(hours=hours))
    return spacecraft, software


def test_a_detumble_through_a_gap_ends_settled_in_sun(tmp_path):
    spacecraft, software = caught_up(tmp_path, TUMBLING, AdcsMode.DETUMBLE, hours=3)

    readings = spacecraft.readings()
    assert software.state.adcs_mode is AdcsMode.SUN
    assert pointing_error_rad(AdcsMode.SUN, readings) < 1e-6
    assert norm(readings.body_rate_rad_s) == 0


def test_nadir_through_a_gap_ends_on_the_earth_turning_with_the_orbit(tmp_path):
    spacecraft, software = caught_up(tmp_path, TURNED, AdcsMode.NADIR, hours=5.5)

    readings = spacecraft.readings()
    assert software.state.adcs_mode is AdcsMode.NADIR
    assert pointing_error_rad(AdcsMode.NADIR, readings) < 1e-6
    assert readings.nadir_direction is not None and readings.velocity_direction is not None
    normal = cross(readings.velocity_direction, readings.nadir_direction)
    rate = readings.body_rate_rad_s
    assert norm(rate) == pytest.approx(readings.orbit_rate_rad_s, rel=1e-6)
    assert norm(cross(rate, normal)) < 1e-6 * norm(rate)
