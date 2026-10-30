"""The bus load as the sum of the subsystems' draws, through the Downlink's tick."""

import math
from dataclasses import replace
from datetime import timedelta

import pytest

from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.tests.flight import NOW, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE, TX_OFF

RAD_S_PER_1000_RPM = 1000 * 2 * math.pi / 60


def test_the_adcs_load_rises_by_a_tenth_of_a_watt_per_wheel_per_1000_rpm(tmp_path):
    still = Flight(tmp_path / "still", pointed(AdcsMode.SUN), SoftwareState())
    spinning = Flight(
        tmp_path / "spinning",
        replace(
            pointed(AdcsMode.SUN),
            wheel_speed_rad_s=(2 * RAD_S_PER_1000_RPM, -RAD_S_PER_1000_RPM, 0.0),
        ),
        SoftwareState(),
    )

    still.fly(1)
    spinning.fly(1)

    still_w = still.spacecraft.power_readings().adcs_load_w
    spinning_w = spinning.spacecraft.power_readings().adcs_load_w
    assert spinning_w - still_w == pytest.approx(0.3, abs=0.01)
    assert (
        spinning.spacecraft.power_readings().bus_load_w
        - still.spacecraft.power_readings().bus_load_w
        == pytest.approx(spinning_w - still_w)
    )


def test_a_dump_turns_the_magnetorquers_on_and_the_adcs_load_up(tmp_path):
    top = ATTITUDE.wheel_top_speed_rad_s
    full = replace(pointed(AdcsMode.SUN), wheel_speed_rad_s=(0.85 * top, -0.5 * top, 0.3 * top))
    flight = Flight(tmp_path, full, SoftwareState())

    flight.fly(1)

    assert flight.software.state.momentum_dumping
    readings = flight.spacecraft.power_readings()
    wheels_w = 0.1 * (0.85 + 0.5 + 0.3) * 6
    dipoles_on = sum(1 for dipole in flight.software.adcs_command.dipole_am2 if dipole != 0)
    assert dipoles_on > 0
    assert readings.adcs_load_w == pytest.approx(0.5 + wheels_w + 0.5 * dipoles_on, abs=0.02)


def test_tx_off_drops_the_uhf_radios_load_by_the_transmitters_draw(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState())
    flight.fly(1)
    before = flight.spacecraft.power_readings()

    flight.software.receive(TX_OFF, NOW + timedelta(seconds=1))
    flight.fly(2)

    after = flight.spacecraft.power_readings()
    assert not flight.software.transmitter_on
    assert (before.uhf_radio_load_w, after.uhf_radio_load_w) == pytest.approx((6.7, 1.2))
    assert before.bus_load_w - after.bus_load_w == pytest.approx(5.5, abs=0.01)


def test_safe_mode_drops_the_bus_load_by_4_w(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState())
    flight.fly(1)
    before = flight.spacecraft.power_readings()

    flight.software.receive(SET_MODE_SAFE, NOW + timedelta(seconds=1))
    flight.fly(1)

    after = flight.spacecraft.power_readings()
    assert before.bus_load_w - after.bus_load_w == pytest.approx(4.0, abs=0.01)
    assert after.uhf_radio_load_w == before.uhf_radio_load_w
