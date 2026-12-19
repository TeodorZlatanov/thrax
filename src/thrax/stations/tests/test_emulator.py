import math
import random
import socket
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.frames import EARTH_ROTATION_RAD_PER_S, greenwich_mean_sidereal_time
from thrax.astro.look_angles import earth_fixed_position
from thrax.astro.propagation import TemeState
from thrax.astro.vector import Vector
from thrax.ground_stations.catalogue import MaintenanceWindow, load_station_catalogue
from thrax.spacecraft_model.figures import load_spacecraft_model
from thrax.stations.allocation import SharedStations, StationChoices
from thrax.stations.app import create_app
from thrax.stations.emulator import GroundStationEmulator, UplinkRadio
from thrax.stations.pass_log import PassLog
from thrax.stations.simulator_position import PositionReading

STATIONS = load_station_catalogue()
PLANA = next(station for station in STATIONS if station.id == "plana")
PLYACHKA = next(station for station in STATIONS if station.id == "satnogs-4111")
MODEL = load_spacecraft_model()
TRANSMITTER = MODEL.radio.transmitter()
UPLINK_RADIO = UplinkRadio(
    frequency_mhz=MODEL.radio.uplink_frequency_mhz.value,
    data_rate_bps=MODEL.radio.uplink_data_rate_bps.value,
    spacecraft_antenna_gain_dbi=MODEL.receiver.antenna_gain_dbi.value,
    spacecraft_noise_temperature_k=MODEL.receiver.system_noise_temperature_k.value,
)
NOW = datetime(2026, 10, 29, 9, 0, tzinfo=UTC)
FRAME = b"\x2b\x20" + bytes(254)


def to_teme(earth_fixed: Vector, utc: datetime) -> Vector:
    angle = greenwich_mean_sidereal_time(utc)
    return Vector(
        earth_fixed.x * math.cos(angle) - earth_fixed.y * math.sin(angle),
        earth_fixed.x * math.sin(angle) + earth_fixed.y * math.cos(angle),
        earth_fixed.z,
    )


def overhead(
    station, utc: datetime, *, altitude_km: float = 500, climbing_km_per_s: float = 0
) -> TemeState:
    """The TEME state straight above `station` at `utc`, `altitude_km` up.

    Over the turning Earth it moves only along the line to the Earth's centre, away from the
    station at `climbing_km_per_s`.
    """
    ground = earth_fixed_position(station.position())
    length = ground.magnitude()
    scale = (length + altitude_km) / length
    position = Vector(ground.x * scale, ground.y * scale, ground.z * scale)
    climb = climbing_km_per_s / length
    # Back in TEME the velocity gains the Earth's turning, ω x r.
    velocity = Vector(
        ground.x * climb - EARTH_ROTATION_RAD_PER_S * position.y,
        ground.y * climb + EARTH_ROTATION_RAD_PER_S * position.x,
        ground.z * climb,
    )
    return TemeState(to_teme(position, utc), to_teme(velocity, utc))


def antipode(state: TemeState) -> TemeState:
    position, velocity = state.position_km, state.velocity_km_per_s
    return TemeState(
        Vector(-position.x, -position.y, -position.z),
        Vector(-velocity.x, -velocity.y, -velocity.z),
    )


class Draws(random.Random):
    """A random source that returns the draws a test chose, in order."""

    def __init__(self, *draws: float) -> None:
        super().__init__()
        self._draws = list(draws)

    def random(self) -> float:
        return self._draws.pop(0)


FAR_KM = 4000
"""Straight up this far, a Yagi's loss probability is tiny but above 0, so a draw of 0 loses."""


def as_yagi(station):
    """`station` with Plana's Yagi, so two stations can be compared on geometry alone."""
    return station.model_copy(update={"uhf_receive": PLANA.uhf_receive})


class FakeYamcs:
    def __init__(self) -> None:
        self.frames: list[bytes] = []

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def send(self, frame: bytes) -> bool:
        self.frames.append(frame)
        return True


def emulator_for(
    stations, yamcs, *draws: float, spacecraft=None, log_pass=None
) -> GroundStationEmulator:
    return GroundStationEmulator(
        stations,
        TRANSMITTER,
        yamcs.send,
        Draws(*draws),
        uplink_radio=UPLINK_RADIO,
        send_up=(spacecraft or FakeYamcs()).send,
        log_pass=log_pass or (lambda _: None),
    )


def test_a_frame_the_prime_station_decodes_is_forwarded_through_it():
    yamcs = FakeYamcs()
    emulator = emulator_for(STATIONS, yamcs, 0.5, 0.5)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    forwarded = emulator.receive(FRAME, NOW)

    assert forwarded
    assert yamcs.frames == [FRAME]
    assert emulator.last_forwarded is not None
    assert emulator.last_forwarded.station == PLANA


def test_a_yagi_is_worth_16_db_of_margin_over_the_satnogs_omni():
    emulator = emulator_for(STATIONS, FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))

    links = emulator.links(NOW)

    # The SatNOGS station is 3 km from Plana, so both are in contact, in catalogue order.
    assert [link.station.id for link in links] == ["plana", "satnogs-4111"]
    plana, plyachka = (link.budget for link in links)
    assert links[0].look_angles.elevation_deg > 89
    assert plana.link_margin_db - plyachka.link_margin_db == pytest.approx(16, abs=0.1)
    assert emulator.prime(NOW) == PLANA


@pytest.mark.parametrize(
    ("climbing_km_per_s", "expected_doppler_shift_hz"),
    # 401.36 MHz * 5 / 299,792.458 km/s = 6,693.96 Hz.
    [(-5, 6693.96), (5, -6693.96)],
)
def test_each_link_carries_its_range_rate_and_doppler_shift(
    climbing_km_per_s, expected_doppler_shift_hz
):
    emulator = emulator_for([PLANA], FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW, climbing_km_per_s=climbing_km_per_s))

    [link] = emulator.links(NOW)

    assert link.range_rate_km_per_s == pytest.approx(climbing_km_per_s, abs=1e-6)
    assert link.doppler_shift_hz == pytest.approx(expected_doppler_shift_hz, abs=0.01)


def test_a_draw_under_the_loss_probability_loses_the_frame_and_one_over_forwards_it():
    yamcs = FakeYamcs()
    # About 1,170 km straight up, the omni's Link margin is near 0 dB.
    position = overhead(PLYACHKA, NOW, altitude_km=1170)
    probe = emulator_for([PLYACHKA], FakeYamcs())
    probe.update_position(NOW, position)
    loss = probe.links(NOW)[0].budget.frame_loss_probability
    assert 0.005 < loss < 0.05
    emulator = emulator_for([PLYACHKA], yamcs, loss / 2, (1 + loss) / 2)
    emulator.update_position(NOW, position)

    assert not emulator.receive(FRAME, NOW)
    assert emulator.receive(FRAME, NOW)
    assert yamcs.frames == [FRAME]
    link = emulator.links(NOW)[0]
    assert (link.frames_received, link.frames_lost) == (1, 1)


def test_only_the_prime_station_forwards_and_a_frame_it_lost_is_lost():
    yamcs = FakeYamcs()
    # Plana decodes the first Frame and Plyachka the second; Plana is the Prime station.
    emulator = emulator_for([PLANA, as_yagi(PLYACHKA)], yamcs, 0.5, 0.0, 0.0, 0.5)
    emulator.update_position(NOW, overhead(PLANA, NOW, altitude_km=FAR_KM))

    assert emulator.receive(FRAME, NOW)
    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == [FRAME]
    plana, plyachka = emulator.links(NOW)
    assert (plana.frames_received, plana.frames_lost) == (1, 1)
    assert (plyachka.frames_received, plyachka.frames_lost) == (1, 1)


def test_the_prime_station_changes_when_the_margins_cross():
    stations = [PLANA, as_yagi(PLYACHKA)]
    yamcs = FakeYamcs()
    emulator = emulator_for(stations, yamcs, 0.5, 0.5, 0.5, 0.5)
    later = NOW + timedelta(seconds=1)

    emulator.update_position(NOW, overhead(PLANA, NOW))
    assert emulator.prime(NOW) == PLANA
    emulator.receive(FRAME, NOW)
    assert emulator.last_forwarded is not None
    assert emulator.last_forwarded.station == PLANA

    emulator.update_position(later, overhead(PLYACHKA, later))
    assert emulator.prime(later) == stations[1]
    emulator.receive(FRAME, later)
    assert emulator.last_forwarded.station == stations[1]


def test_equal_margins_go_to_the_station_first_in_the_catalogue():
    twin = PLANA.model_copy(update={"id": "plana-twin", "name": "Plana twin"})
    emulator = emulator_for([twin, PLANA], FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert emulator.prime(NOW) == twin


def test_counts_start_at_aos_and_the_totals_stay_from_los_to_the_next_aos():
    emulator = emulator_for([PLANA], FakeYamcs(), 0.5, 0.0, 0.5)
    first_aos = NOW
    los = NOW + timedelta(seconds=2)
    next_aos = NOW + timedelta(seconds=3)

    emulator.update_position(first_aos, overhead(PLANA, first_aos, altitude_km=FAR_KM))
    emulator.receive(FRAME, first_aos)
    emulator.receive(FRAME, first_aos)
    emulator.update_position(los, antipode(overhead(PLANA, los)))

    assert emulator.links(los) == []
    [last_pass] = emulator.last_passes()
    assert (last_pass.station, last_pass.los) == (PLANA, los)
    assert (last_pass.frames_received, last_pass.frames_lost) == (1, 1)

    emulator.update_position(next_aos, overhead(PLANA, next_aos))
    assert emulator.last_passes() == []
    emulator.receive(FRAME, next_aos)
    [link] = emulator.links(next_aos)
    assert (link.frames_received, link.frames_lost) == (1, 0)


def test_a_frame_is_dropped_when_no_station_can_see_the_spacecraft():
    yamcs = FakeYamcs()
    emulator = emulator_for(STATIONS, yamcs)
    emulator.update_position(NOW, antipode(overhead(PLANA, NOW)))

    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == []


def test_a_frame_is_dropped_without_a_position():
    yamcs = FakeYamcs()
    emulator = emulator_for(STATIONS, yamcs)
    emulator.update_position(NOW, None)

    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == []


def test_a_frame_is_dropped_when_the_position_is_more_than_3_seconds_old():
    yamcs = FakeYamcs()
    emulator = emulator_for(STATIONS, yamcs)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert not emulator.receive(FRAME, NOW + timedelta(seconds=3.5))
    assert yamcs.frames == []
    assert emulator.links(NOW + timedelta(seconds=3.5)) == []
    assert emulator.prime(NOW + timedelta(seconds=3.5)) is None


def in_maintenance(station, start: datetime, end: datetime):
    """`station` with one maintenance window, from `start` up to `end`."""
    window = MaintenanceWindow(start=start, end=end, reason="Antenna service")
    return station.model_copy(update={"maintenance_windows": [window]})


def test_a_station_in_maintenance_gets_no_link_and_is_never_prime_despite_the_best_margin():
    yamcs = FakeYamcs()
    plana = in_maintenance(PLANA, NOW, NOW + timedelta(hours=1))
    # Plana's Yagi beats the omni by 16 dB, so only maintenance can keep it from being Prime.
    emulator = emulator_for([plana, PLYACHKA], yamcs, 0.5)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert [link.station.id for link in emulator.links(NOW)] == ["satnogs-4111"]
    assert emulator.prime(NOW) == PLYACHKA
    assert emulator.receive(FRAME, NOW)
    assert emulator.last_forwarded is not None
    assert emulator.last_forwarded.station == PLYACHKA


def test_a_station_in_maintenance_forwards_nothing():
    yamcs = FakeYamcs()
    emulator = emulator_for([in_maintenance(PLANA, NOW, NOW + timedelta(hours=1))], yamcs)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == []
    assert emulator.prime(NOW) is None
    assert emulator.last_passes() == []


def test_a_station_is_back_in_contact_when_its_window_ends():
    end = NOW + timedelta(seconds=1)
    emulator = emulator_for([in_maintenance(PLANA, NOW, end)], FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))
    assert emulator.links(NOW) == []

    emulator.update_position(end, overhead(PLANA, end))

    [link] = emulator.links(end)
    assert link.station.id == "plana"


def test_a_window_starting_mid_pass_ends_that_station_s_pass_and_keeps_its_totals():
    window_start = NOW + timedelta(seconds=2)
    plana = in_maintenance(PLANA, window_start, window_start + timedelta(hours=1))
    plyachka = as_yagi(PLYACHKA)
    yamcs = FakeYamcs()
    emulator = emulator_for([plana, plyachka], yamcs, 0.5, 0.5, 0.0, 0.5, 0.5)
    emulator.update_position(NOW, overhead(PLANA, NOW, altitude_km=FAR_KM))
    emulator.receive(FRAME, NOW)
    emulator.receive(FRAME, NOW)

    emulator.update_position(window_start, overhead(PLANA, window_start, altitude_km=FAR_KM))

    [last_pass] = emulator.last_passes()
    assert (last_pass.station, last_pass.los) == (plana, window_start)
    assert (last_pass.frames_received, last_pass.frames_lost) == (1, 1)
    assert [link.station.id for link in emulator.links(window_start)] == ["satnogs-4111"]
    assert emulator.prime(window_start) == plyachka
    assert emulator.receive(FRAME, window_start)
    assert len(yamcs.frames) == 2


def a_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_contact_reports_each_link_the_prime_station_and_the_last_frame(tmp_path):
    yamcs = FakeYamcs()
    port = a_free_udp_port()
    app = create_app(
        stations=STATIONS,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=lambda: PositionReading(utc=NOW, teme=overhead(PLANA, NOW)),
        yamcs_link=yamcs,
        frames_port=port,
        uplink_radio=UPLINK_RADIO,
        simulator_link=FakeYamcs(),
        commands_port=None,
        pass_log=PassLog(tmp_path),
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        deadline = time.monotonic() + 2
        while not yamcs.frames and time.monotonic() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as simulator:
                simulator.sendto(FRAME, ("127.0.0.1", port))
            time.sleep(0.05)
        contact = client.get("/contact").json()

    assert yamcs.frames[0] == FRAME
    assert contact["prime"] == "plana"
    assert [link["station_id"] for link in contact["links"]] == ["plana", "satnogs-4111"]
    plana = contact["links"][0]
    assert plana["aos"] == "2026-10-29T09:00:00Z"
    assert set(plana) == {
        "station_id",
        "station_name",
        "aos",
        "elevation_deg",
        "azimuth_deg",
        "range_km",
        "range_rate_km_s",
        "doppler_shift_hz",
        "path_loss_db",
        "eb_n0_db",
        "link_margin_db",
        "frames_received",
        "frames_lost",
        "uplink",
        "sband",
    }
    assert set(plana["uplink"]) == {"eb_n0_db", "link_margin_db", "command_frames_sent"}
    assert contact["links"][1]["uplink"] is None
    assert contact["uplink_station"] == "plana"
    assert contact["command_frames_dropped"] == 0
    assert [station["can_transmit"] for station in contact["stations"]] == [
        True,
        True,
        True,
        True,
        True,
        False,
    ]
    assert plana["station_name"] == "Plana"
    assert plana["elevation_deg"] > 89
    assert plana["range_km"] == pytest.approx(500, abs=1)
    assert plana["range_rate_km_s"] == pytest.approx(0, abs=1e-6)
    assert plana["doppler_shift_hz"] == pytest.approx(0, abs=0.01)
    assert plana["link_margin_db"] > 20
    assert plana["frames_received"] >= 1
    assert plana["frames_lost"] == 0
    assert contact["last_passes"] == []
    assert contact["last_frame"]["station_id"] == "plana"
    assert contact["last_frame"]["station_name"] == "Plana"
    assert [station["station_id"] for station in contact["stations"]] == [
        station.id for station in STATIONS
    ]
    assert {station["status"] for station in contact["stations"]} == {"online"}


def test_contact_gives_each_station_s_status_and_running_window_in_catalogue_order(tmp_path):
    hartebeesthoek = in_maintenance(STATIONS[3], NOW - timedelta(hours=1), NOW + timedelta(hours=1))
    dubbo = in_maintenance(STATIONS[4], NOW + timedelta(hours=1), NOW + timedelta(hours=2))
    stations = [*STATIONS[:3], hartebeesthoek, dubbo, STATIONS[5]]
    app = create_app(
        stations=stations,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=lambda: None,
        yamcs_link=FakeYamcs(),
        frames_port=None,
        uplink_radio=UPLINK_RADIO,
        simulator_link=FakeYamcs(),
        commands_port=None,
        pass_log=PassLog(tmp_path),
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        contact = client.get("/contact").json()

    online = {
        "status": "online",
        "maintenance": None,
        "offline_until": None,
        "can_transmit": True,
        "serving": None,
    }
    assert contact["stations"] == [
        {"station_id": "plana", **online},
        {"station_id": "svalbard", **online},
        {"station_id": "punta-arenas", **online},
        {
            "station_id": "hartebeesthoek",
            "status": "maintenance",
            "maintenance": {
                "start": "2026-10-29T08:00:00Z",
                "end": "2026-10-29T10:00:00Z",
                "reason": "Antenna service",
            },
            "offline_until": None,
            "can_transmit": True,
            "serving": None,
        },
        {"station_id": "dubbo", **online},
        {"station_id": "satnogs-4111", **online, "can_transmit": False},
    ]


def test_contact_lists_a_station_s_last_pass_after_its_los(tmp_path):
    readings = iter(
        [
            PositionReading(utc=NOW, teme=overhead(PLANA, NOW)),
            PositionReading(utc=NOW, teme=antipode(overhead(PLANA, NOW))),
        ]
    )
    last = PositionReading(utc=NOW, teme=antipode(overhead(PLANA, NOW)))
    app = create_app(
        stations=STATIONS,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=lambda: next(readings, last),
        yamcs_link=FakeYamcs(),
        frames_port=None,
        uplink_radio=UPLINK_RADIO,
        simulator_link=FakeYamcs(),
        commands_port=None,
        pass_log=PassLog(tmp_path),
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        time.sleep(0.1)
        contact = client.get("/contact").json()

    assert contact["links"] == []
    assert contact["prime"] is None
    assert contact["last_passes"] == [
        {
            "station_id": "plana",
            "los": "2026-10-29T09:00:00Z",
            "frames_received": 0,
            "frames_lost": 0,
            "command_frames_sent": 0,
        },
        {
            "station_id": "satnogs-4111",
            "los": "2026-10-29T09:00:00Z",
            "frames_received": 0,
            "frames_lost": 0,
            "command_frames_sent": 0,
        },
    ]


def test_contact_without_a_position_has_no_links(tmp_path):
    app = create_app(
        stations=STATIONS,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=lambda: None,
        yamcs_link=FakeYamcs(),
        frames_port=None,
        uplink_radio=UPLINK_RADIO,
        simulator_link=FakeYamcs(),
        commands_port=None,
        pass_log=PassLog(tmp_path),
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        contact = client.get("/contact").json()

    assert {key: value for key, value in contact.items() if key != "stations"} == {
        "kind": "contact",
        "utc": "2026-10-29T09:00:00Z",
        "links": [],
        "prime": None,
        "uplink_station": None,
        "command_frames_dropped": 0,
        "last_passes": [],
        "last_frame": None,
    }


COMMAND = bytes.fromhex("20b20013001864c00100062f11010000d8a9c618")
"""PING's TC Frame, as Yamcs sends it: 20 octets."""


def test_a_command_frame_goes_up_through_the_uplink_station():
    spacecraft = FakeYamcs()
    emulator = emulator_for(STATIONS, FakeYamcs(), 0.5, spacecraft=spacecraft)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    reached = emulator.uplink(COMMAND, NOW)

    assert reached
    assert spacecraft.frames == [COMMAND]
    assert emulator.uplink_station(NOW) == PLANA
    [plana, _] = emulator.links(NOW)
    assert plana.uplink is not None
    assert plana.uplink.command_frames_sent == 1


def test_a_command_frame_is_dropped_and_counted_with_no_station_in_contact():
    spacecraft = FakeYamcs()
    emulator = emulator_for(STATIONS, FakeYamcs(), spacecraft=spacecraft)
    emulator.update_position(NOW, antipode(overhead(PLANA, NOW)))

    assert not emulator.uplink(COMMAND, NOW)
    assert not emulator.uplink(COMMAND, NOW)

    assert spacecraft.frames == []
    assert emulator.uplink_station(NOW) is None
    assert emulator.command_frames_dropped == 2


def test_a_plyachka_only_pass_drops_every_command_frame():
    spacecraft = FakeYamcs()
    emulator = emulator_for([PLYACHKA], FakeYamcs(), spacecraft=spacecraft)
    emulator.update_position(NOW, overhead(PLYACHKA, NOW))

    assert emulator.prime(NOW) == PLYACHKA
    assert not emulator.uplink(COMMAND, NOW)
    assert emulator.uplink_station(NOW) is None
    assert emulator.command_frames_dropped == 1
    [link] = emulator.links(NOW)
    assert link.uplink is None


def test_a_command_frame_is_dropped_when_the_position_is_old():
    emulator = emulator_for(STATIONS, FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert not emulator.uplink(COMMAND, NOW + timedelta(seconds=4))
    assert emulator.command_frames_dropped == 1


def test_a_receive_only_station_is_never_the_uplink_station():
    # Plyachka is in contact beside Plana but can't transmit.
    emulator = emulator_for([PLYACHKA, PLANA], FakeYamcs())
    emulator.update_position(NOW, overhead(PLYACHKA, NOW))

    assert emulator.uplink_station(NOW) == PLANA


def test_the_uplink_station_moves_to_the_better_uplink_margin():
    plyachka_yagi = PLYACHKA.model_copy(
        update={"uhf_receive": PLANA.uhf_receive, "uhf_transmit": PLANA.uhf_transmit}
    )
    emulator = emulator_for([PLANA, plyachka_yagi], FakeYamcs())
    later = NOW + timedelta(seconds=1)

    emulator.update_position(NOW, overhead(PLANA, NOW))
    assert emulator.uplink_station(NOW) == PLANA

    emulator.update_position(later, overhead(PLYACHKA, later))
    assert emulator.uplink_station(later) == plyachka_yagi


def test_equal_uplink_margins_go_to_the_station_first_in_the_catalogue():
    twin = PLANA.model_copy(update={"id": "plana-twin", "name": "Plana twin"})
    emulator = emulator_for([twin, PLANA], FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert emulator.uplink_station(NOW) == twin


def test_a_lost_command_frame_still_counts_as_sent():
    spacecraft = FakeYamcs()
    emulator = emulator_for([PLANA], FakeYamcs(), 0.0, spacecraft=spacecraft)
    emulator.update_position(NOW, overhead(PLANA, NOW, altitude_km=FAR_KM))

    reached = emulator.uplink(COMMAND, NOW)

    assert not reached
    assert spacecraft.frames == []
    [link] = emulator.links(NOW)
    assert link.uplink is not None
    assert link.uplink.command_frames_sent == 1
    assert emulator.command_frames_dropped == 0


def test_the_command_frames_sent_stay_with_the_pass_totals_after_los():
    emulator = emulator_for([PLANA], FakeYamcs(), 0.5, 0.5)
    emulator.update_position(NOW, overhead(PLANA, NOW))
    emulator.uplink(COMMAND, NOW)
    emulator.uplink(COMMAND, NOW)

    later = NOW + timedelta(minutes=20)
    emulator.update_position(later, antipode(overhead(PLANA, later)))

    [last] = emulator.last_passes()
    assert last.command_frames_sent == 2


def test_a_station_in_maintenance_never_transmits():
    plana = in_maintenance(PLANA, NOW - timedelta(hours=1), NOW + timedelta(hours=1))
    emulator = emulator_for([plana, PLYACHKA], FakeYamcs())
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert emulator.uplink_station(NOW) is None
    assert not emulator.uplink(COMMAND, NOW)


def test_contact_forwards_command_frames_from_yamcs_to_the_simulator(tmp_path):
    simulator = FakeYamcs()
    port = a_free_udp_port()
    app = create_app(
        stations=STATIONS,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=lambda: PositionReading(utc=NOW, teme=overhead(PLANA, NOW)),
        yamcs_link=FakeYamcs(),
        frames_port=None,
        uplink_radio=UPLINK_RADIO,
        simulator_link=simulator,
        commands_port=port,
        pass_log=PassLog(tmp_path),
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        deadline = time.monotonic() + 2
        while not simulator.frames and time.monotonic() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as yamcs:
                yamcs.sendto(COMMAND, ("127.0.0.1", port))
            time.sleep(0.05)
        contact = client.get("/contact").json()

    assert simulator.frames[0] == COMMAND
    assert contact["uplink_station"] == "plana"
    assert contact["links"][0]["uplink"]["command_frames_sent"] >= 1
    assert contact["links"][0]["uplink"]["link_margin_db"] > 20


def test_a_station_serving_another_spacecraft_hears_nothing_from_this_one(tmp_path):
    shared = SharedStations(StationChoices(tmp_path), tmp_path)
    heard: dict[int, list[bytes]] = {1: [], 2: []}
    passes: list = []
    emulators = {
        number: GroundStationEmulator(
            [PLANA],
            TRANSMITTER,
            heard[number].append,
            random.Random(1),
            uplink_radio=UPLINK_RADIO,
            send_up=heard[number].append,
            log_pass=passes.append,
            allocation=shared.for_spacecraft(number),
        )
        for number in heard
    }
    later = NOW + timedelta(seconds=1)

    emulators[1].update_position(NOW, overhead(PLANA, NOW))
    emulators[2].update_position(NOW, overhead(PLANA, NOW))
    for emulator in emulators.values():
        emulator.receive(FRAME, NOW)
        emulator.uplink(FRAME, NOW)

    assert len(heard[1]) == 2
    assert heard[2] == []
    assert emulators[2].command_frames_dropped == 1

    emulators[1].update_position(later, antipode(overhead(PLANA, later)))
    emulators[2].update_position(later, overhead(PLANA, later))
    emulators[2].receive(FRAME, later)

    assert len(heard[2]) == 1
    assert len(passes) == 1
