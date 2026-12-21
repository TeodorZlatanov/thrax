"""Two spacecraft of different models flown side by side: their own start, Frames and Commands."""

import json
import math
import struct
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from thrax.element_sets.store import ElementSetStore
from thrax.fleet.registry import BALKAN_1, BALKAN_2
from thrax.pointing.law import AdcsMode
from thrax.sim.app import create_app
from thrax.sim.attitude import AttitudeFigures, AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.ccsds import tm_frame
from thrax.sim.downlink import Downlink
from thrax.sim.flight import commissioned, onboard_software_from, spacecraft_from
from thrax.sim.housekeeping import OnboardMode
from thrax.sim.onboard.software import FailureReason
from thrax.sim.power import PowerFigures, advance
from thrax.sim.tests.command_by_hand import ping_frame_by_hand
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.tests.recorded_payload import IMG_CAPTURE_PAN
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import MODEL_FILES, ModelName, load_spacecraft_model

NOW = datetime(2026, 12, 19, 10, tzinfo=UTC)
SIXTEEN_U = load_spacecraft_model("16U")

BALKAN_1_ELEMENTS = {
    "OBJECT_NAME": "BALKAN-1",
    "OBJECT_ID": "2025-009C",
    "EPOCH": "2026-12-18T12:36:03.287520",
    "MEAN_MOTION": 15.27209864,
    "ECCENTRICITY": 0.00076171,
    "INCLINATION": 97.3784,
    "RA_OF_ASC_NODE": 69.5743,
    "ARG_OF_PERICENTER": 53.7763,
    "MEAN_ANOMALY": 306.4179,
    "EPHEMERIS_TYPE": 0,
    "CLASSIFICATION_TYPE": "U",
    "NORAD_CAT_ID": BALKAN_1,
    "ELEMENT_SET_NO": 999,
    "REV_AT_EPOCH": 10687,
    "BSTAR": 0.00012183071,
    "MEAN_MOTION_DOT": 3.177e-5,
    "MEAN_MOTION_DDOT": 0,
}


def test_a_spacecraft_added_to_the_fleet_starts_ready_to_work() -> None:
    state = commissioned(SIXTEEN_U, NOW)

    assert state.energy_wh == 198
    assert state.attitude == AttitudeState()
    assert state.software.mode is OnboardMode.NOMINAL
    assert state.software.adcs_mode is AdcsMode.SUN
    assert state.software.payload_store == ()


def test_a_frame_carries_the_spacecraft_id_it_is_sent_with() -> None:
    frame = tm_frame([], master_count=1, virtual_count=1, spacecraft_id=0x0B3)

    assert struct.unpack(">H", frame[:2])[0] >> 4 & 0x3FF == 0x0B3


@pytest.mark.parametrize(("spacecraft_id", "heard"), [(0x0B2, True), (0x0B3, False)])
def test_a_command_for_another_spacecraft_is_dropped(spacecraft_id: int, *, heard: bool) -> None:
    software = onboard_software_from(
        commissioned(SIXTEEN_U, NOW),
        SIXTEEN_U,
        live_mission_start=NOW,
        spacecraft_id=spacecraft_id,
    )

    software.receive(ping_frame_by_hand(1), NOW)

    assert bool(software.take_packets(1000)) is heard


def test_the_simulator_flies_the_orbit_of_the_number_it_is_given(tmp_path: Path) -> None:
    orbit, state = tmp_path / "orbit", tmp_path / "state"
    orbit.mkdir()
    state.mkdir()
    ElementSetStore(orbit, BALKAN_1).add(BALKAN_1_ELEMENTS, fetched_at=NOW, source_url="test")
    flights = {
        number: create_app(
            state_folder=state,
            orbit_data_folder=orbit,
            now=lambda: NOW,
            spacecraft_model=SIXTEEN_U,
            catalogue_number=number,
            added_at=NOW - timedelta(days=1),
        )
        for number in (BALKAN_1, BALKAN_2)
    }

    with TestClient(flights[BALKAN_1]) as client:
        assert client.get("/position").json()["kind"] == "position"
    saved = json.loads((state / "clock-state.json").read_text())
    assert saved["live_mission_start"] == "2026-12-18"
    with TestClient(flights[BALKAN_2]) as client:
        assert client.get("/position").json()["kind"] == "no_orbit_data"


def test_the_16u_keeps_its_battery_through_an_orbit() -> None:
    """An independent hand calculation of one 94.3-minute orbit, 35 of them in eclipse.

    With the transmitter on it draws 0.4 + 1.2 + 5.5 + 1.0 + 17.4 = 25.5 W, so the eclipse takes
    25.5 x 35/60 = 14.9 Wh, 7.5% of 198 Wh. Sunlight then puts in (76.8 - 25.5) x 59.3/60
    = 50.7 Wh, more than enough.
    """
    figures = PowerFigures.from_model(SIXTEEN_U.power)

    after_eclipse = advance(198, figures, seconds=35 * 60, sunlit=False)
    after_sunlight = advance(after_eclipse, figures, seconds=59.3 * 60, sunlit=True)

    assert 198 - after_eclipse == pytest.approx(14.875)
    assert after_sunlight == 198


def test_the_16u_wheels_hold_a_wheel_speed_of_6000_rpm() -> None:
    figures = AttitudeFigures.from_model(SIXTEEN_U.attitude)

    assert figures.wheel_momentum_nms == pytest.approx(0.120)


@pytest.mark.parametrize("has_imager", [True, False])
def test_a_spacecraft_without_an_imager_knows_no_imager_command(*, has_imager: bool) -> None:
    at = datetime(2026, 10, 30, 13, tzinfo=UTC)
    software = onboard_software_from(
        commissioned(SIXTEEN_U, at), SIXTEEN_U, live_mission_start=at, has_imager=has_imager
    )

    software.receive(IMG_CAPTURE_PAN, at)

    refusals = [
        report.source_data[-1] for report in software.take_reports(1000) if report.subtype == 2
    ]
    assert refusals == ([] if has_imager else [FailureReason.UNKNOWN_COMMAND])


SCENARIO_ORBIT = json.loads(
    (
        Path(__file__).parents[4] / "operations/scenarios/element-sets/balkan-2-2026-10-29.json"
    ).read_text()
)["element_set"]


@pytest.mark.parametrize(
    ("name", "mode", "lowest_pct"),
    [
        ("3U", AdcsMode.SUN, 84),
        ("6U", AdcsMode.SUN, 84),
        ("8U", AdcsMode.SUN, 84),
        ("16U", AdcsMode.SUN, 84),
        ("3U", AdcsMode.NADIR, 73),
        ("6U", AdcsMode.NADIR, 82),
        ("8U", AdcsMode.NADIR, None),
        ("16U", AdcsMode.NADIR, 84),
    ],
)
def test_every_model_flies_a_day_in_sun_and_in_nadir_with_no_temperature_alarm(
    tmp_path: Path, name: ModelName, mode: AdcsMode, lowest_pct: float | None
) -> None:
    """From 85% State of charge; `lowest_pct` is None for the 8U, whose loads outrun NADIR."""
    model = load_spacecraft_model(name)
    start = datetime(2026, 10, 29, 23, 40, tzinfo=UTC)
    fresh = commissioned(model, start)
    state = replace(
        fresh,
        energy_wh=0.85 * model.power.battery.capacity_wh,
        software=replace(fresh.software, adcs_mode=mode),
    )
    store_recorded_element_set(tmp_path, SCENARIO_ORBIT)
    spacecraft = spacecraft_from(state, model, TruePosition(ElementSetStore(tmp_path)))
    software = onboard_software_from(state, model, live_mission_start=start)

    catch_up(spacecraft, software, start + timedelta(days=1))

    day = [recorded.sample for recorded in software.state.store]
    assert len(day) == 24 * 60
    # The WARN ranges of the spacecraft database.
    assert all(0 <= sample.battery_temperature_c <= 45 for sample in day)
    assert all(-20 <= sample.onboard_computer_temperature_c <= 75 for sample in day)
    assert all(-80 <= sample.solar_array_temperature_c <= 100 for sample in day)
    assert all(-40 <= sample.structure_temperature_c <= 85 for sample in day)
    if lowest_pct is None:
        # Measured: 18.6 hours.
        assert software.state.safe_since is not None
        assert software.state.safe_since - start > timedelta(hours=18)
    else:
        assert software.state.safe_since is None
        assert min(sample.state_of_charge_pct for sample in day) > lowest_pct


@pytest.mark.parametrize("name", MODEL_FILES)
def test_every_model_holds_its_pointing_charge_and_temperatures(
    tmp_path: Path, name: ModelName
) -> None:
    """One orbit with the transmitter on, inside the limits its Telemetry is checked against."""
    model = load_spacecraft_model(name)
    start = datetime(2026, 10, 28, 12, tzinfo=UTC)
    state = commissioned(model, start)
    store_recorded_element_set(tmp_path)
    spacecraft = spacecraft_from(state, model, TruePosition(ElementSetStore(tmp_path)))
    software = onboard_software_from(state, model, live_mission_start=start)
    downlink = Downlink(spacecraft, software, lambda _: None)
    charges, batteries, computers, loads, wheels = [], [], [], [], []

    for second in range(1, 5680):
        downlink.transmit(start + timedelta(seconds=second))
        power = spacecraft.power_readings()
        charges.append(power.state_of_charge_pct)
        loads.append(power.bus_load_w)
        readings = spacecraft.readings()
        batteries.append(readings.battery_temperature_c)
        computers.append(readings.onboard_computer_temperature_c)
        wheels.append(max(abs(speed) for speed in readings.wheel_speed_rad_s) * 60 / math.tau)

    assert software.state.adcs_mode is AdcsMode.SUN
    assert min(charges) > 80
    assert min(batteries) > 0
    assert max(batteries) < 45
    assert min(computers) > -20
    assert max(computers) < 75
    assert max(wheels) < 4800
    assert max(loads) < (20 if name in ("3U", "6U") else 40)
