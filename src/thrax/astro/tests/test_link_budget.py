import math

import pytest

from thrax.astro.link_budget import (
    Receiver,
    Transmitter,
    frame_loss_probability,
    free_space_path_loss_db,
    link_budget,
    patch_gain_dbi,
    qpsk_frame_loss_probability,
)

# BALKAN-2-SIM's radio and a Yagi station, as plain numbers so this test stays inside `astro`.
BALKAN_2_SIM = Transmitter(
    frequency_mhz=401.360, power_dbm=30.0, antenna_gain_dbi=0.0, data_rate_bps=9600
)
YAGI = Receiver(
    antenna_gain_dbic=15.5,
    system_noise_temperature_k=225,
    losses_db=3 + 0.5 + 1,
    required_eb_n0_db=13.4,
    implementation_loss_db=1,
)
SPEED_OF_LIGHT_M_S = 299_792_458


def loss_at_margin(margin_db: float) -> float:
    """The Frame loss probability at a Link margin, for a modem needing 13.4 + 1 dB."""
    return frame_loss_probability(13.4 + 1 + margin_db, implementation_loss_db=1)


def test_free_space_path_loss_matches_the_textbook_formula_at_1000_km_and_400_mhz():
    wavelength_m = SPEED_OF_LIGHT_M_S / 400e6
    textbook = 20 * math.log10(4 * math.pi * 1_000_000 / wavelength_m)

    assert free_space_path_loss_db(1000, 400) == pytest.approx(textbook, abs=0.01)
    assert free_space_path_loss_db(1000, 400) == pytest.approx(144.49, abs=0.01)


def test_a_yagi_station_has_about_11_db_of_margin_at_2000_km():
    budget = link_budget(2000, BALKAN_2_SIM, YAGI)

    assert budget.eirp_dbw == pytest.approx(0.0)
    assert budget.path_loss_db == pytest.approx(150.54, abs=0.01)
    assert budget.received_power_dbw == pytest.approx(-139.54, abs=0.01)
    assert budget.carrier_to_noise_density_db_hz == pytest.approx(65.54, abs=0.01)
    assert budget.eb_n0_db == pytest.approx(25.72, abs=0.01)
    assert budget.link_margin_db == pytest.approx(11.32, abs=0.01)
    assert budget.frame_loss_probability < 1e-12


@pytest.mark.parametrize(
    ("margin_db", "probability"),
    [(0, 0.018), (-1, 0.16), (-3, 0.986)],
)
def test_frame_loss_probability_at_a_margin(margin_db, probability):
    assert loss_at_margin(margin_db) == pytest.approx(probability, abs=0.005)


def test_a_large_margin_loses_no_frames():
    assert loss_at_margin(11) == pytest.approx(0, abs=1e-12)


def test_frame_loss_falls_as_the_margin_rises():
    margins = [-5 + step / 2 for step in range(28)]
    losses = [loss_at_margin(margin) for margin in margins]

    assert losses == sorted(losses, reverse=True)
    assert len(set(losses)) == len(losses)


# The uplink: a Yagi station's 50 W into its 15.5 dBic Yagi, to BALKAN-2-SIM's 0 dBi antenna and a
# 1,000 K receiver, with the same losses and modem as the downlink.
YAGI_UPLINK = Transmitter(
    frequency_mhz=401.360,
    power_dbm=10 * math.log10(50 * 1000),
    antenna_gain_dbi=15.5,
    data_rate_bps=9600,
)
SPACECRAFT_RECEIVER = Receiver(
    antenna_gain_dbic=0.0,
    system_noise_temperature_k=1000,
    losses_db=3 + 0.5 + 1,
    required_eb_n0_db=13.4,
    implementation_loss_db=1,
)
PING_FRAME_OCTETS = 20


def test_the_uplink_budget_at_2000_km_step_by_step():
    # By hand: 16.99 + 15.5 dBW, less 150.54 dB of path and 4.5 dB of losses, over a noise density
    # of 10 log10(k x 1000 K) = -198.60 dBW/Hz, at 9600 bit/s.
    budget = link_budget(2000, YAGI_UPLINK, SPACECRAFT_RECEIVER)

    assert budget.eirp_dbw == pytest.approx(32.49, abs=0.01)
    assert budget.received_power_dbw == pytest.approx(-122.55, abs=0.01)
    assert budget.carrier_to_noise_density_db_hz == pytest.approx(76.05, abs=0.01)
    assert budget.eb_n0_db == pytest.approx(36.22, abs=0.01)
    assert budget.link_margin_db == pytest.approx(21.82, abs=0.01)


def test_lost_commands_are_rare_from_5_degrees_to_overhead():
    # 2121 km is the range at 5 degrees elevation for a 517 km orbit; 517 km is straight up.
    for range_km in (2121, 517):
        budget = link_budget(range_km, YAGI_UPLINK, SPACECRAFT_RECEIVER)
        assert budget.link_margin_db > 20
        loss = frame_loss_probability(
            budget.eb_n0_db, implementation_loss_db=1, frame_octets=PING_FRAME_OCTETS
        )
        assert loss < 1e-12


def test_a_longer_frame_is_more_likely_to_be_lost():
    short = frame_loss_probability(14.4, implementation_loss_db=1, frame_octets=20)
    long = frame_loss_probability(14.4, implementation_loss_db=1, frame_octets=256)

    assert 0 < short < long
    assert long == pytest.approx(1 - (1 - short) ** (256 / 20), rel=1e-6)


def test_coherent_qpsk_loses_a_bit_in_100_000_at_9_6_db():
    # A 1-octet Frame's loss is nearly 8 bits' error rate.
    loss = qpsk_frame_loss_probability(9.6, 0.0, frame_octets=1)

    assert loss / 8 == pytest.approx(1.0e-5, rel=0.1)


def test_a_longer_qpsk_frame_is_lost_more_often():
    short = qpsk_frame_loss_probability(10.6, 1.0, frame_octets=256)
    long = qpsk_frame_loss_probability(10.6, 1.0, frame_octets=1115)

    assert long > short


@pytest.mark.parametrize(
    ("off_boresight_deg", "gain_dbi"), [(0, 5.0), (35, 2.0), (70, -7.0), (90, -10.0), (180, -10.0)]
)
def test_the_patch_is_3_db_down_at_half_its_beamwidth_and_never_below_minus_10(
    off_boresight_deg, gain_dbi
):
    gain = patch_gain_dbi(off_boresight_deg, boresight_dbi=5.0, beamwidth_deg=70.0)

    assert gain == pytest.approx(gain_dbi)
