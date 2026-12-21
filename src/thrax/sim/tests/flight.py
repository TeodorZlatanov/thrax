"""A spacecraft flown a second at a time through the Downlink's tick, on the recorded orbit."""

import math
from datetime import timedelta

from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import AdcsMode, target_axes
from thrax.pointing.rotation import axis_angle, from_axes, norm, product, scale, unit
from thrax.sim.attitude import AttitudeState
from thrax.sim.downlink import Downlink
from thrax.sim.onboard.adcs import pointing_error_rad
from thrax.sim.onboard.software import OnboardSoftware, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.onboard import ATTITUDE, THERMAL, onboard_software
from thrax.sim.tests.recorded_orbit import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    store_recorded_element_set,
)
from thrax.sim.thermal import Temperatures
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
NOW = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
ORBIT_S = 5_700


class Flight:
    """A spacecraft and its Onboard Software, ticked a second at a time by the Downlink."""

    def __init__(
        self,
        folder,
        attitude: AttitudeState,
        software: SoftwareState,
        *,
        energy_wh: float = 80.0,
        temperatures: Temperatures | None = None,
    ) -> None:
        folder.mkdir(exist_ok=True)
        store_recorded_element_set(folder)
        self.spacecraft = Spacecraft(
            OnboardState(
                energy_wh=energy_wh,
                at=NOW,
                frames_sent=0,
                packets_sent=0,
                attitude=attitude,
                temperatures=temperatures or Temperatures(),
            ),
            figures=FIGURES,
            attitude=ATTITUDE,
            thermal=THERMAL,
            true_position=TruePosition(ElementSetStore(folder)),
        )
        self.software: OnboardSoftware = onboard_software(software)
        self.downlink = Downlink(self.spacecraft, self.software, lambda _: None)
        self.seconds = 0

    def fly(self, seconds: int) -> None:
        for _ in range(seconds):
            self.seconds += 1
            self.downlink.transmit(NOW + timedelta(seconds=self.seconds))

    def fly_until(self, done, *, at_most: int) -> int:
        """Fly until `done(self)` holds; return the seconds it took."""
        start = self.seconds
        while not done(self):
            assert self.seconds - start < at_most, "didn't happen in time"
            self.fly(1)
        return self.seconds - start

    @property
    def mode(self) -> AdcsMode:
        return self.software.state.adcs_mode

    def rate(self) -> float:
        return norm(self.spacecraft.readings().body_rate_rad_s)

    def pointing_error(self) -> float:
        return pointing_error_rad(self.mode, self.spacecraft.readings())


def pointed(mode: AdcsMode, *, turned_by_deg: float = 0.0) -> AttitudeState:
    """The attitude at NOW settled in `mode`, then turned about its X axis."""
    true = Orbit(RECORDED_ELEMENT_SET).state_at(NOW)
    position = (true.position_km.x, true.position_km.y, true.position_km.z)
    velocity = (true.velocity_km_per_s.x, true.velocity_km_per_s.y, true.velocity_km_per_s.z)
    sun = sun_position(NOW)
    axes = target_axes(mode, unit((sun.x, sun.y, sun.z)), scale(unit(position), -1), unit(velocity))
    assert axes is not None
    turn = axis_angle((1.0, 0.0, 0.0), math.radians(turned_by_deg))
    return AttitudeState(quaternion=product(from_axes(*axes), turn))
