"""A spacecraft flown a second at a time through the Downlink's tick, on the recorded orbit."""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import ARRAYS_AXIS, AdcsMode, target_axes
from thrax.pointing.rotation import (
    IDENTITY,
    Quaternion,
    Vec3,
    angle_between,
    axis_angle,
    from_axes,
    norm,
    product,
    scale,
    unit,
)
from thrax.sim.attitude import AttitudeState
from thrax.sim.downlink import Downlink
from thrax.sim.onboard.adcs import pointing_error_rad
from thrax.sim.onboard.software import OnboardSoftware, SoftwareState
from thrax.sim.onboard.target import GroundTarget, target_sight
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
        start: datetime = NOW,
        elements: dict = RECORDED_ELEMENT_SET,
    ) -> None:
        folder.mkdir(exist_ok=True)
        store_recorded_element_set(folder, elements)
        self.spacecraft = Spacecraft(
            OnboardState(
                energy_wh=energy_wh,
                at=start,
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
        self.start = start
        self.seconds = 0

    def fly(self, seconds: int) -> None:
        for _ in range(seconds):
            self.seconds += 1
            self.downlink.transmit(self.now)

    def fly_until(self, done, *, at_most: int) -> int:
        """Fly until `done(self)` holds; return the seconds it took."""
        start = self.seconds
        while not done(self):
            assert self.seconds - start < at_most, "didn't happen in time"
            self.fly(1)
        return self.seconds - start

    @property
    def now(self) -> datetime:
        return self.start + timedelta(seconds=self.seconds)

    @property
    def mode(self) -> AdcsMode:
        return self.software.state.adcs_mode

    def rate(self) -> float:
        return norm(self.spacecraft.readings().body_rate_rad_s)

    def pointing_error(self) -> float:
        readings, state = self.spacecraft.readings(), self.software.state
        sight = (
            target_sight(state.target, readings)
            if state.adcs_mode is AdcsMode.TARGET and state.target is not None
            else None
        )
        return pointing_error_rad(state.adcs_mode, readings, sight)

    def turning_error(self) -> float:
        """The angle between the arrays and where the mode's law would have them, in radians."""
        readings = self.spacecraft.readings()
        axes = target_axes(
            self.mode,
            readings.sun_direction,
            readings.nadir_direction,
            readings.velocity_direction,
        )
        assert axes is not None
        return angle_between(ARRAYS_AXIS, axes[1])


def directions(at: datetime, elements: dict = RECORDED_ELEMENT_SET) -> tuple[Vec3, Vec3, Vec3]:
    """The directions in TEME to the Sun and the nadir, and of travel, at `at`."""
    true = Orbit(elements).state_at(at)
    position = (true.position_km.x, true.position_km.y, true.position_km.z)
    velocity = (true.velocity_km_per_s.x, true.velocity_km_per_s.y, true.velocity_km_per_s.z)
    sun = sun_position(at)
    return unit((sun.x, sun.y, sun.z)), scale(unit(position), -1), unit(velocity)


@dataclass(frozen=True)
class Navigation:
    """Where the spacecraft is, read by a body lying along TEME's own axes."""

    position_km: Vec3
    velocity_km_per_s: Vec3
    sidereal_angle_rad: float
    quaternion: Quaternion = IDENTITY


def line_of_sight(target: GroundTarget, at: datetime) -> Vec3:
    """The direction in TEME from BALKAN-2-SIM to `target`, which must be in view at `at`."""
    true = Orbit(RECORDED_ELEMENT_SET).state_at(at)
    position, velocity = true.position_km, true.velocity_km_per_s
    sight = target_sight(
        target,
        Navigation(
            position_km=(position.x, position.y, position.z),
            velocity_km_per_s=(velocity.x, velocity.y, velocity.z),
            sidereal_angle_rad=greenwich_mean_sidereal_time(at),
        ),
    )
    assert sight is not None
    return sight.direction


def pointed(
    mode: AdcsMode,
    *,
    turned_by_deg: float = 0.0,
    at: datetime = NOW,
    elements: dict = RECORDED_ELEMENT_SET,
    target: GroundTarget | None = None,
) -> AttitudeState:
    """The attitude at `at` settled in `mode`, then turned about its X axis."""
    sight = None if target is None else line_of_sight(target, at)
    axes = target_axes(mode, *directions(at, elements), sight)
    assert axes is not None
    turn = axis_angle((1.0, 0.0, 0.0), math.radians(turned_by_deg))
    return AttitudeState(quaternion=product(from_axes(*axes), turn))
