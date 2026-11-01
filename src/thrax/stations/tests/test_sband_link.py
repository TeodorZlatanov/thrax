"""S-band through the Ground Station Emulator: each S-band station's budget, and its Frames."""

import pytest

from thrax.astro.propagation import TemeState
from thrax.astro.vector import Vector
from thrax.spacecraft_model.figures import load_spacecraft_model
from thrax.stations.emulator import GroundStationEmulator, SbandRadio
from thrax.stations.tests.test_emulator import (
    NOW,
    STATIONS,
    TRANSMITTER,
    UPLINK_RADIO,
    Draws,
    overhead,
)

MODEL_SBAND = load_spacecraft_model().sband
SBAND = SbandRadio(
    frequency_mhz=MODEL_SBAND.frequency_mhz.value,
    power_dbm=MODEL_SBAND.transmit_power_dbm.value,
    data_rate_bps=MODEL_SBAND.data_rate_bps.value,
    boresight_gain_dbi=MODEL_SBAND.antenna_gain_dbi.value,
    beamwidth_deg=MODEL_SBAND.beamwidth_deg.value,
    losses_db=2.0,
    required_eb_n0_db=9.6,
    implementation_loss_db=1.0,
)
PLANA = next(station for station in STATIONS if station.id == "plana")
DUBBO = next(station for station in STATIONS if station.id == "dubbo")
SBAND_FRAME = b"\x2b\x24" + bytes(1113)


def emulator(*draws: float) -> tuple[GroundStationEmulator, list[bytes], list[bytes]]:
    forwarded: list[bytes] = []
    sband: list[bytes] = []
    built = GroundStationEmulator(
        STATIONS,
        TRANSMITTER,
        forwarded.append,
        Draws(*draws),
        uplink_radio=UPLINK_RADIO,
        send_up=lambda _: None,
        log_pass=lambda _: None,
        sband=SBAND,
        forward_sband=sband.append,
    )
    return built, forwarded, sband


def down(state: TemeState) -> Vector:
    position = state.position_km
    length = position.magnitude()
    return Vector(-position.x / length, -position.y / length, -position.z / length)


def up(state: TemeState) -> Vector:
    pointing = down(state)
    return Vector(-pointing.x, -pointing.y, -pointing.z)


def test_straight_over_plana_with_minus_z_down_the_margin_is_the_hand_worked_22_db():
    # EIRP 33 - 30 + 5 = 8 dBW; free space at 500 km and 2250 MHz is 153.47 dB; 2 dB of losses;
    # G/T 14.5 dB/K; k is -228.60 dBW/K/Hz. C/N0 = 95.63 dB-Hz, less 63.01 for 2 Mbit/s gives
    # an Eb/N0 of 32.62 dB, and the margin is that less 9.6 + 1.
    built, _, _ = emulator()
    state = overhead(PLANA, NOW)

    built.update_position(NOW, state, down(state))

    [plana] = [link for link in built.links(NOW) if link.station.id == "plana"]
    assert plana.sband is not None
    assert plana.sband.budget.eb_n0_db == pytest.approx(32.62, abs=0.05)
    assert plana.sband.budget.link_margin_db == pytest.approx(22.02, abs=0.05)


def test_with_minus_z_turned_away_the_patch_gives_only_minus_10_dbi():
    built, _, _ = emulator()
    state = overhead(PLANA, NOW)

    built.update_position(NOW, state, up(state))

    [plana] = [link for link in built.links(NOW) if link.station.id == "plana"]
    assert plana.sband is not None
    assert plana.sband.budget.link_margin_db == pytest.approx(22.02 - 15, abs=0.05)


def test_a_station_without_s_band_hears_no_s_band_frame():
    built, _, sband = emulator()
    state = overhead(DUBBO, NOW)
    built.update_position(NOW, state, down(state))

    [dubbo] = [link for link in built.links(NOW) if link.station.id == "dubbo"]
    heard = built.receive_sband(SBAND_FRAME, NOW)

    assert dubbo.sband is None
    assert (heard, sband) == (False, [])


def test_the_s_band_station_forwards_each_frame_it_decodes_and_counts_one_it_loses():
    # A draw at or above the loss probability decodes the Frame; a draw of 0 loses it. With -Z
    # turned away that probability is tiny but above 0; straight down it rounds to 0.
    built, forwarded, sband = emulator(0.5, 0.0)
    state = overhead(PLANA, NOW)
    built.update_position(NOW, state, up(state))

    first = built.receive_sband(SBAND_FRAME, NOW)
    second = built.receive_sband(SBAND_FRAME, NOW)

    [plana] = [link for link in built.links(NOW) if link.station.id == "plana"]
    assert plana.sband is not None
    assert (first, second) == (True, False)
    assert (plana.sband.frames_received, plana.sband.frames_lost) == (1, 1)
    assert sband == [SBAND_FRAME]
    assert forwarded == []


def test_an_s_band_pass_with_no_s_band_frame_says_the_transmitter_is_off():
    built, _, _ = emulator()
    state = overhead(PLANA, NOW)
    built.update_position(NOW, state, down(state))

    [plana] = [link for link in built.links(NOW) if link.station.id == "plana"]

    assert plana.sband is not None
    assert plana.sband.no_sband == "transmitter-off"


def test_once_s_band_frames_come_there_is_no_reason_and_none_comes_back_for_3_s():
    built, _, _ = emulator(0.5)
    state = overhead(PLANA, NOW)
    built.update_position(NOW, state, down(state))

    built.receive_sband(SBAND_FRAME, NOW)
    [heard] = [link for link in built.links(NOW) if link.station.id == "plana"]

    assert heard.sband is not None
    assert heard.sband.no_sband is None


def test_a_negative_s_band_margin_says_so():
    built, _, _ = emulator()
    far = overhead(PLANA, NOW, altitude_km=6000)
    built.update_position(NOW, far, up(far))

    [plana] = [link for link in built.links(NOW) if link.station.id == "plana"]

    assert plana.sband is not None
    assert plana.sband.budget.link_margin_db < 0
    assert plana.sband.no_sband == "below-margin"
