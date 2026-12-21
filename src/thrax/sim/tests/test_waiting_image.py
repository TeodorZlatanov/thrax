"""IMG_CAPTURE in NADIR: the spacecraft turns along its track first, flown from the Command on."""

import json
import math
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from thrax.astro.frames import geodetic_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit
from thrax.pointing.law import ARRAYS_AXIS, AdcsMode, target_axes
from thrax.pointing.rotation import angle_between
from thrax.sim.catch_up import catch_up
from thrax.sim.faults import FaultEffects
from thrax.sim.housekeeping import OnboardMode, ScheduleState
from thrax.sim.onboard.payload import (
    CAPTURE_REPORT,
    PAYLOAD_SERVICE,
    Bands,
    ImageRecord,
    WaitingImage,
)
from thrax.sim.onboard.software import FailureReason, Report, SoftwareState
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.tests.flight import NOW, Flight, pointed
from thrax.sim.tests.onboard import COLD, TUMBLING, onboard_software
from thrax.sim.tests.recorded_adcs import ADCS_MODE_NADIR, ADCS_MODE_SUN
from thrax.sim.tests.recorded_commands import SET_MODE_NOMINAL, SET_MODE_SAFE
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET
from thrax.sim.tests.recorded_payload import (
    IMG_CAPTURE_ALL,
    IMG_CAPTURE_PAN,
    TIME_TAGGED_IMG_CAPTURE_PAN,
    TIME_TAGGED_IMG_CAPTURE_PAN_AT,
)
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME
from thrax.sim.tests.recorded_schedule import SCHEDULE_DISABLE
from thrax.sim.tests.test_target import adcs_target

QUARTER_S = 1425
TURN_AT_MOST_S = 180


def in_nadir(
    folder,
    *,
    start: datetime = NOW,
    mode: AdcsMode = AdcsMode.NADIR,
    transmitter_on: bool = True,
) -> Flight:
    """A spacecraft settled and turning in `mode`, a minute after `start`."""
    software = SoftwareState(adcs_mode=mode, transmitter_on=transmitter_on)
    flight = Flight(folder, pointed(mode, at=start), software, start=start)
    flight.fly(60)
    return flight


def send(flight: Flight, frame: bytes) -> list[Report]:
    """Send a Command and return the reports it brings down at once."""
    flight.software.receive(frame, flight.now)
    return flight.software.take_reports(10_000)


def fly_to_the_image(flight: Flight, *, at_most: int = TURN_AT_MOST_S) -> ImageRecord:
    """Fly until the next Image is kept, and return it."""
    kept = len(flight.software.state.payload_store)
    flight.fly_until(lambda f: len(f.software.state.payload_store) > kept, at_most=at_most + 5)
    return flight.software.state.payload_store[-1]


def captures(reports: list[Report]) -> list[Report]:
    return [
        report
        for report in reports
        if (report.service, report.subtype) == (PAYLOAD_SERVICE, CAPTURE_REPORT)
    ]


def refusal(reports: list[Report]) -> int | None:
    return next((report.source_data[-1] for report in reports if report.subtype == 2), None)


def from_along_the_track_deg(flight: Flight) -> float:
    """The arrays' angle from where they stand with the imager's line across the travel."""
    readings = flight.spacecraft.readings()
    axes = target_axes(
        AdcsMode.NADIR,
        readings.sun_direction,
        readings.nadir_direction,
        readings.velocity_direction,
        along_track=True,
    )
    assert axes is not None
    return math.degrees(angle_between(ARRAYS_AXIS, axes[1]))


@pytest.mark.parametrize("quarter", range(4))
def test_sent_in_nadir_the_image_starts_within_3_minutes_once_turned_along_the_track(
    tmp_path, quarter
):
    flight = in_nadir(tmp_path, start=NOW + timedelta(seconds=quarter * QUARTER_S))
    sent_at = flight.now
    assert from_along_the_track_deg(flight) > 10

    assert refusal(send(flight, IMG_CAPTURE_PAN)) is None
    image = fly_to_the_image(flight)

    assert timedelta(seconds=30) < image.taken_at - sent_at < timedelta(seconds=TURN_AT_MOST_S)
    assert from_along_the_track_deg(flight) < 1
    # Neither OFF TARGET nor BLURRED, by the limits ops judges an Image by.
    assert image.adcs_mode is AdcsMode.NADIR
    assert image.sight is not None
    assert image.pointing_error_deg < 1
    assert image.rate_error_deg_s < 0.05


def test_after_the_image_nadir_goes_back_to_following_the_sun(tmp_path):
    flight = in_nadir(tmp_path)
    send(flight, IMG_CAPTURE_PAN)
    fly_to_the_image(flight)
    turned_away = flight.turning_error()

    flight.fly(300)

    assert math.degrees(turned_away) > 10
    assert math.degrees(flight.turning_error()) < 1


def time_tagged(folder, *, before: timedelta = timedelta(minutes=12)) -> Flight:
    """A spacecraft in NADIR with an IMG_CAPTURE in its Onboard Schedule, `before` its time."""
    flight = in_nadir(folder, start=TIME_TAGGED_IMG_CAPTURE_PAN_AT - before)
    assert refusal(send(flight, TIME_TAGGED_IMG_CAPTURE_PAN)) is None
    return flight


def test_a_time_tagged_image_is_taken_at_its_time_after_turning_from_5_minutes_before(tmp_path):
    flight = time_tagged(tmp_path)

    flight.fly(6 * 60 - 1)
    assert math.degrees(flight.turning_error()) < 1
    flight.fly(5 * 60)
    assert from_along_the_track_deg(flight) < 1
    image = fly_to_the_image(flight, at_most=5)

    assert abs(image.taken_at - TIME_TAGGED_IMG_CAPTURE_PAN_AT) < timedelta(seconds=2)
    assert image.pointing_error_deg < 1
    assert image.rate_error_deg_s < 0.05


def plan_a_place(flight: Flight) -> None:
    """Send ADCS_TARGET as a plan does before the time-tagged Image: a place 1° off the track."""
    position = Orbit(RECORDED_ELEMENT_SET).state_at(TIME_TAGGED_IMG_CAPTURE_PAN_AT).position_km
    below = geodetic_position(teme_to_earth_fixed(position, TIME_TAGGED_IMG_CAPTURE_PAN_AT))
    place = (round(below.latitude_deg * 1e6), round((below.longitude_deg + 1) * 1e6))
    assert refusal(send(flight, adcs_target(*place))) is None


def assert_on_target_and_on_time(image: ImageRecord) -> None:
    assert image.adcs_mode is AdcsMode.TARGET
    assert abs(image.taken_at - TIME_TAGGED_IMG_CAPTURE_PAN_AT) < timedelta(seconds=2)
    assert image.off_nadir_deg > 5
    assert image.pointing_error_deg < 1
    assert image.rate_error_deg_s < 0.05


def test_an_imaging_plans_target_and_capture_come_out_on_target_and_on_time(tmp_path):
    flight = time_tagged(tmp_path)
    flight.fly(6 * 60)
    plan_a_place(flight)

    flight.fly(5 * 60)

    assert_on_target_and_on_time(fly_to_the_image(flight, at_most=5))


def test_an_imaging_plans_capture_is_on_target_and_on_time_while_thrax_is_off(tmp_path):
    flight = time_tagged(tmp_path)
    flight.fly(6 * 60)
    plan_a_place(flight)

    catch_up(flight.spacecraft, flight.software, flight.now + timedelta(hours=1))

    [image] = flight.software.state.payload_store
    assert_on_target_and_on_time(image)


@pytest.mark.parametrize("how", ["disabled", "suspended"])
def test_with_the_schedule_off_the_spacecraft_doesnt_turn_for_a_time_tagged_image(tmp_path, how):
    flight = time_tagged(tmp_path)
    if how == "disabled":
        send(flight, SCHEDULE_DISABLE)
    else:
        send(flight, SET_MODE_SAFE)
        # Back in NOMINAL and NADIR the schedule stays SUSPENDED until it is enabled.
        flight.software.receive(SET_MODE_NOMINAL, flight.now)
        flight.software.receive(ADCS_MODE_NADIR, flight.now)
        assert flight.software.state.schedule_state is ScheduleState.SUSPENDED

    flight.fly(6 * 60)
    furthest = 0.0
    while flight.now < TIME_TAGGED_IMG_CAPTURE_PAN_AT + timedelta(seconds=10):
        flight.fly(1)
        furthest = max(furthest, math.degrees(flight.turning_error()))

    assert furthest < 1
    assert flight.software.state.payload_store == ()


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.TARGET])
def test_in_any_other_mode_the_image_starts_at_the_next_tick(tmp_path, mode):
    flight = in_nadir(tmp_path, mode=mode)
    send(flight, IMG_CAPTURE_PAN)

    flight.fly(1)

    assert flight.software.imager_capturing


def test_leaving_nadir_lets_the_waiting_image_start_at_once(tmp_path):
    flight = in_nadir(tmp_path)
    send(flight, IMG_CAPTURE_PAN)
    flight.fly(5)
    assert not flight.software.imager_capturing

    send(flight, ADCS_MODE_SUN)
    flight.fly(1)

    assert flight.software.imager_capturing


def test_after_5_minutes_of_waiting_the_image_is_taken_as_the_spacecraft_points(tmp_path):
    flight = in_nadir(tmp_path)
    # With wheel Z seized the spacecraft can't turn about the imager's axis.
    flight.spacecraft.take_faults(FaultEffects(seized_wheel=2))
    sent_at = flight.now
    send(flight, IMG_CAPTURE_PAN)

    image = fly_to_the_image(flight, at_most=300)

    assert image.taken_at - sent_at == timedelta(minutes=5)
    assert from_along_the_track_deg(flight) > 1


def test_safe_mode_drops_the_waiting_image(tmp_path):
    flight = in_nadir(tmp_path)
    send(flight, IMG_CAPTURE_PAN)
    flight.fly(5)

    send(flight, SET_MODE_SAFE)
    flight.fly(400)

    assert flight.software.state.mode is OnboardMode.SAFE
    assert flight.software.state.waiting_image is None
    assert flight.software.state.payload_store == ()


def test_a_second_capture_is_refused_as_busy_while_one_waits(tmp_path):
    flight = in_nadir(tmp_path)
    send(flight, IMG_CAPTURE_PAN)
    flight.fly(5)

    assert refusal(send(flight, IMG_CAPTURE_ALL)) == FailureReason.IMAGER_BUSY
    assert fly_to_the_image(flight).bands is Bands.PAN


def saved_and_loaded(folder, state: SoftwareState, change: Callable[[dict], None]) -> SoftwareState:
    store = OnboardStateStore(folder)
    store.save(OnboardState(energy_wh=50.0, at=NOW, frames_sent=0, packets_sent=0, software=state))
    saved = json.loads((folder / STATE_FILE_NAME).read_text())
    change(saved["software"])
    (folder / STATE_FILE_NAME).write_text(json.dumps(saved))
    return store.load_or_start_full(
        NOW, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    ).software


def test_a_waiting_image_survives_a_save_and_load(tmp_path):
    flight = in_nadir(tmp_path / "flight")
    send(flight, IMG_CAPTURE_ALL)
    flight.fly(5)
    before = flight.software.state

    loaded = saved_and_loaded(tmp_path, before, lambda _: None)

    assert loaded.waiting_image == before.waiting_image
    assert loaded.waiting_image == WaitingImage(
        bands=Bands.ALL, time_tagged=False, since=flight.now - timedelta(seconds=5)
    )
    assert refusal_of_a_capture(loaded) == FailureReason.IMAGER_BUSY


def refusal_of_a_capture(state: SoftwareState) -> int | None:
    software = onboard_software(state)
    software.receive(IMG_CAPTURE_PAN, NOW)
    return refusal(software.take_reports(10_000))


def test_an_older_state_file_loads_with_no_image_waiting(tmp_path):
    def before_images_waited(software: dict) -> None:
        del software["waiting_image"]

    loaded = saved_and_loaded(tmp_path, SoftwareState(), before_images_waited)

    assert loaded.waiting_image is None
    assert refusal_of_a_capture(loaded) is None


def test_an_image_that_waited_is_reported_at_once_and_again_at_the_next_command(tmp_path):
    # With the transmitter off the reports stay onboard, for the test to take.
    flight = in_nadir(tmp_path, transmitter_on=False)
    send(flight, IMG_CAPTURE_PAN)

    fly_to_the_image(flight)
    [at_once] = captures(flight.software.take_reports(10_000))
    [again] = captures(send(flight, RECORDED_PING_FRAME))

    assert again == at_once
    assert captures(send(flight, RECORDED_PING_FRAME)) == []


def test_a_capture_due_soon_after_a_gap_finds_the_spacecraft_already_turned(tmp_path):
    flight = time_tagged(tmp_path, before=timedelta(minutes=30))

    catch_up(
        flight.spacecraft,
        flight.software,
        TIME_TAGGED_IMG_CAPTURE_PAN_AT - timedelta(minutes=1),
    )

    assert from_along_the_track_deg(flight) < 1


def test_a_time_tagged_image_due_while_thrax_is_off_is_taken_at_its_time(tmp_path):
    flight = time_tagged(tmp_path, before=timedelta(minutes=30))

    catch_up(
        flight.spacecraft,
        flight.software,
        TIME_TAGGED_IMG_CAPTURE_PAN_AT + timedelta(hours=8),
    )

    [image] = flight.software.state.payload_store
    assert image.taken_at == TIME_TAGGED_IMG_CAPTURE_PAN_AT
    assert image.sight is not None
    assert image.pointing_error_deg < 1
    assert image.rate_error_deg_s < 0.05
    # Its report waits for the ground, and NADIR has gone back to following the Sun.
    assert captures(flight.software.take_reports(10_000)) == []
    assert len(captures(send(flight, RECORDED_PING_FRAME))) == 1
    assert math.degrees(flight.turning_error()) < 1
    assert flight.software.state.mode is OnboardMode.NOMINAL


def test_an_image_waiting_as_thrax_stops_is_taken_in_the_gap(tmp_path):
    flight = in_nadir(tmp_path)
    send(flight, IMG_CAPTURE_PAN)
    flight.fly(5)
    sent_at = flight.now

    catch_up(flight.spacecraft, flight.software, flight.now + timedelta(hours=1))

    [image] = flight.software.state.payload_store
    assert image.taken_at - sent_at < timedelta(minutes=5)
    assert flight.software.state.waiting_image is None
