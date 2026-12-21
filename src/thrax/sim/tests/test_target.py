"""TARGET: ADCS_TARGET points the imager at a place on the ground, and the ADCS follows it."""

import json
import math
from datetime import UTC, datetime, timedelta

import pytest

from thrax.astro.frames import geodetic_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit
from thrax.pointing.law import AdcsMode
from thrax.pointing.rotation import angle_between
from thrax.sim.housekeeping import SafeReason
from thrax.sim.onboard.software import FailureReason, OnboardSoftware, SoftwareState
from thrax.sim.onboard.target import GroundTarget, target_sight
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.tests.flight import NOW, Flight, pointed
from thrax.sim.tests.onboard import COLD, TUMBLING, onboard_software
from thrax.sim.tests.recorded_adcs import ADCS_MODE_SUN
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET
from thrax.sim.tests.recorded_payload import IMG_CAPTURE_PAN
from thrax.sim.tests.recorded_ping import with_packet

AT = datetime(2026, 10, 30, 13, 0, tzinfo=UTC)
IMAGER = (0.0, 0.0, -1.0)


def adcs_target(latitude_microdeg: int, longitude_microdeg: int) -> bytes:
    """ADCS_TARGET's Frame: ADCS_MODE's as Yamcs sent it, with function 11 and the point."""
    packet = bytearray(ADCS_MODE_SUN[5:-2])
    arguments = latitude_microdeg.to_bytes(4, signed=True) + longitude_microdeg.to_bytes(
        4, signed=True
    )
    packet = packet[:9] + (11).to_bytes(4) + arguments + b"\0\0"
    packet[4:6] = (len(packet) - 7).to_bytes(2)
    return with_packet(ADCS_MODE_SUN, bytes(packet))


def subtypes(software: OnboardSoftware) -> list[tuple[int, bytes]]:
    return [(report.subtype, report.source_data) for report in software.take_reports(10_000)]


def below(seconds: int, *, east_deg: float = 0.0) -> GroundTarget:
    """The point under BALKAN-2-SIM `seconds` after NOW, moved east by `east_deg`."""
    utc = NOW + timedelta(seconds=seconds)
    position = Orbit(RECORDED_ELEMENT_SET).state_at(utc).position_km
    ground = geodetic_position(teme_to_earth_fixed(position, utc))
    return GroundTarget(ground.latitude_deg, ground.longitude_deg + east_deg)


def ground_distance_km(latitude_deg: float, longitude_deg: float, target: GroundTarget) -> float:
    """The great-circle distance from a point to `target`, on a 6371 km sphere."""
    a, b = math.radians(latitude_deg), math.radians(target.latitude_deg)
    across = math.radians(longitude_deg - target.longitude_deg)
    cosine = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(across)
    return 6371.0 * math.acos(min(1.0, cosine))


def target_error_deg(flight: Flight, target: GroundTarget) -> float:
    sight = target_sight(target, flight.spacecraft.readings())
    assert sight is not None
    return math.degrees(angle_between(IMAGER, sight.direction))


def test_adcs_target_switches_to_target_at_its_point_and_completes():
    software = onboard_software(SoftwareState(adcs_mode=AdcsMode.NADIR))

    software.receive(adcs_target(42_697_700, 23_321_900), AT)

    assert software.state.adcs_mode is AdcsMode.TARGET
    target = software.state.target
    assert target is not None
    assert (target.latitude_deg, target.longitude_deg) == pytest.approx((42.6977, 23.3219))
    assert [subtype for subtype, _ in subtypes(software)] == [1, 7]


@pytest.mark.parametrize(("latitude", "longitude"), [(90_000_001, 0), (0, -180_000_001)])
def test_a_point_off_the_earth_is_refused(latitude, longitude):
    software = onboard_software()

    software.receive(adcs_target(latitude, longitude), AT)

    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.ARGUMENT_OUT_OF_RANGE)
    assert software.state.adcs_mode is AdcsMode.SUN


def test_in_safe_mode_adcs_target_is_refused():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT)

    software.receive(adcs_target(42_697_700, 23_321_900), AT)

    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.NOT_ALLOWED_IN_SAFE_MODE)
    assert software.state.adcs_mode is AdcsMode.SUN


def test_adcs_mode_cant_set_target_without_a_point():
    packet = bytearray(ADCS_MODE_SUN[5:-2])
    packet[13] = AdcsMode.TARGET
    software = onboard_software()

    software.receive(with_packet(ADCS_MODE_SUN, bytes(packet)), AT)

    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.ARGUMENT_OUT_OF_RANGE)


def test_from_nadir_target_settles_on_a_point_20_degrees_off_within_5_minutes(tmp_path):
    target = below(240, east_deg=2.0)
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.TARGET, target=target)
    )

    seconds = flight.fly_until(lambda f: target_error_deg(f, target) < 0.2, at_most=300)
    flight.fly(30)

    assert seconds < 300
    assert target_error_deg(flight, target) < 0.2
    sight = flight.spacecraft.readings().imager_sight
    assert sight is not None
    # Half the 19.4 km swath is 9.7 km: within 2 km, the point is well inside the scene.
    assert ground_distance_km(sight.latitude_deg, sight.longitude_deg, target) < 2.0


def test_target_follows_its_point_as_the_spacecraft_passes(tmp_path):
    target = below(120, east_deg=1.5)
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.TARGET, target=target)
    )
    flight.fly_until(lambda f: target_error_deg(f, target) < 0.2, at_most=300)

    worst = 0.0
    for _ in range(60):
        flight.fly(1)
        worst = max(worst, target_error_deg(flight, target))

    assert worst < 0.2


def test_target_follows_a_whole_pass_with_its_line_across_the_travel_and_no_half_turn(tmp_path):
    target = below(420, east_deg=1.5)
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.TARGET, target=target)
    )
    flight.fly_until(lambda f: target_sight(target, f.spacecraft.readings()), at_most=300)
    flight.fly(240)

    worst, fastest, along = 0.0, 0.0, []
    while target_sight(target, flight.spacecraft.readings()) is not None:
        worst = max(worst, target_error_deg(flight, target))
        fastest = max(fastest, math.degrees(flight.rate()))
        travel = flight.spacecraft.readings().velocity_direction
        assert travel is not None
        along.append(travel[0])
        flight.fly(1)

    assert len(along) > 300
    assert worst < 0.2
    # Following the place takes at most 0.85 °/s as it passes; a half turn would add 1 °/s.
    assert fastest < 1
    # X keeps to one way along the travel throughout.
    assert min(along) * max(along) > 0


def test_with_its_point_below_the_horizon_target_holds_nadir(tmp_path):
    here = below(0)
    antipode = GroundTarget(-here.latitude_deg, here.longitude_deg + 180)
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.NADIR),
        SoftwareState(adcs_mode=AdcsMode.TARGET, target=antipode),
    )

    flight.fly(120)

    assert flight.mode is AdcsMode.TARGET
    assert math.degrees(flight.pointing_error()) < 0.1


def test_a_capture_in_target_reports_its_off_nadir_angle(tmp_path):
    target = below(240, east_deg=2.0)
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.TARGET, target=target)
    )
    flight.fly(239)
    flight.software.receive(IMG_CAPTURE_PAN, NOW + timedelta(seconds=flight.seconds))
    flight.fly(1)
    nadir = flight.spacecraft.readings().nadir_direction
    assert nadir is not None
    expected = math.degrees(angle_between(IMAGER, nadir))
    flight.fly(4)

    [image] = flight.software.state.payload_store
    assert image.adcs_mode is AdcsMode.TARGET
    assert image.off_nadir_deg == pytest.approx(expected, abs=0.2)
    assert 5 < image.off_nadir_deg < 15


def test_the_target_is_saved_and_loaded(tmp_path):
    target = GroundTarget(42.6977, 23.3219)
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(
            energy_wh=50.0,
            at=AT,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(adcs_mode=AdcsMode.TARGET, target=target),
        )
    )

    loaded = store.load_or_start_full(
        AT, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    ).software
    assert (loaded.adcs_mode, loaded.target) == (AdcsMode.TARGET, target)
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    assert saved["software"]["target"] == {"latitude_deg": 42.6977, "longitude_deg": 23.3219}


def captured_image(flight: Flight):
    """Send IMG_CAPTURE now, fly until its scene is kept, and return the Image."""
    flight.software.receive(IMG_CAPTURE_PAN, NOW + timedelta(seconds=flight.seconds))
    flight.fly_until(lambda f: f.software.state.payload_store, at_most=180)
    return flight.software.state.payload_store[-1]


def test_a_settled_nadir_capture_reports_little_rate_error(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR))
    flight.fly(120)

    image = captured_image(flight)

    # NADIR turns once an orbit, 0.063 °/s, give or take what is left of its turn along the track.
    assert image.body_rate_deg_s == pytest.approx(0.063, abs=0.025)
    assert image.rate_error_deg_s < 0.05


def test_a_settled_target_capture_reports_little_rate_error(tmp_path):
    target = below(240, east_deg=2.0)
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.TARGET, target=target)
    )
    flight.fly_until(lambda f: target_error_deg(f, target) < 0.2, at_most=300)
    flight.fly(30)

    image = captured_image(flight)

    assert image.body_rate_deg_s > 0.3
    assert image.rate_error_deg_s < 0.05


def test_a_capture_mid_slew_reports_the_slew_as_rate_error(tmp_path):
    target = below(240, east_deg=2.0)
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.NADIR, turned_by_deg=60.0),
        SoftwareState(adcs_mode=AdcsMode.TARGET, target=target),
    )
    flight.fly(20)

    image = captured_image(flight)

    assert image.rate_error_deg_s > 0.5
