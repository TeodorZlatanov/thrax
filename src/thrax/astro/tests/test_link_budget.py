import math

import pytest

from thrax.astro.link_budget import (
    Receiver,
    Transmitter,
    frame_loss_probability,
    free_space_path_loss_db,
    link_budget,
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
