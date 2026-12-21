"""BALKAN-2-SIM as the Simulator flies it: the true position, the power and the attitude."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from thrax.astro.eclipse import Eclipse, find_eclipses, shadow
from thrax.astro.frames import (
    greenwich_mean_sidereal_time,
    teme_state_to_earth_fixed,
    teme_to_earth_fixed,
)
from thrax.astro.ground_point import ground_point
from thrax.astro.magnetic_field import dipole_field
from thrax.astro.propagation import PropagationError, TemeState
from thrax.astro.sun import sun_position
from thrax.astro.vector import Vector
from thrax.pointing.law import ARRAYS_AXIS, IMAGER_AXIS
from thrax.pointing.rotation import (
    ZERO,
    Quaternion,
    Vec3,
    angle_between,
    cross,
    dot,
    norm,
    scale,
    to_body,
    to_inertial,
    unit,
)
from thrax.sim.attitude import (
    AT_REST,
    Actuators,
    AttitudeFigures,
    AttitudeState,
    propagate,
)
from thrax.sim.faults import FaultEffects
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import (
    NOMINAL,
    Loads,
    PowerFigures,
    PowerReadings,
    advance_through,
    readings,
)
from thrax.sim.thermal import Heating, Surroundings, Temperatures, ThermalFigures, step
from thrax.sim.true_position import OrbitSource

NANOTESLA = 1e-9
EARTH_RADIUS_KM = 6378.137
THERMAL_STEP = timedelta(seconds=10)
"""The longest step the thermal model takes, well under the onboard computer's 135 s."""

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImagerSight:
    """Where the imager's axis meets the ground, and how far and which way the track runs."""

    latitude_deg: float
    longitude_deg: float
    slant_range_km: float
    heading_deg: float


@dataclass(frozen=True)
class SensorReadings:
    """Everything the Onboard Software's sensors read at one moment, perfect and in SI units.

    Body-frame vectors are unit directions except the field and the rates.
    """

    state_of_charge_pct: float
    battery_voltage_v: float
    battery_current_a: float
    solar_input_w: float
    solar_array_current_a: float
    bus_load_w: float
    onboard_computer_load_w: float
    adcs_load_w: float
    uhf_radio_load_w: float
    heater_load_w: float
    sband_load_w: float
    body_rate_rad_s: Vec3
    magnetic_field_t: Vec3
    sun_direction: Vec3
    nadir_direction: Vec3 | None
    velocity_direction: Vec3 | None
    orbit_rate_rad_s: float
    quaternion: Quaternion
    wheel_speed_rad_s: Vec3
    temperatures: Temperatures
    imager_sight: ImagerSight | None
    """None when -Z misses the Earth, or there is no orbit."""
    position_km: Vec3 | None = None
    """The GPS's position in TEME; None without an orbit."""
    velocity_km_per_s: Vec3 | None = None
    sidereal_angle_rad: float = 0.0
    """Greenwich mean sidereal time: how far the Earth has turned from TEME's X."""

    @property
    def battery_temperature_c(self) -> float:
        """The battery's temperature, as its sensor reads it."""
        return self.temperatures.battery_c

    @property
    def onboard_computer_temperature_c(self) -> float:
        """The onboard computer's temperature, as its sensor reads it."""
        return self.temperatures.onboard_computer_c

    @property
    def solar_array_temperature_c(self) -> float:
        """The solar array's temperature, as its sensor reads it."""
        return self.temperatures.solar_array_c

    @property
    def structure_temperature_c(self) -> float:
        """The structure's temperature, as its sensor reads it."""
        return self.temperatures.structure_c


class Spacecraft:
    """The simulated spacecraft, moved forward in time by `advance_to`.

    The battery is advanced over the eclipses between the last time and now, whether that is one
    second or the hours the platform was off, so the live and catch-up paths are the same. The
    attitude is propagated under the actuators last commanded, or, in the catch-up, set to the
    attitude it would have settled in.
    """

    def __init__(
        self,
        state: OnboardState,
        *,
        figures: PowerFigures,
        attitude: AttitudeFigures,
        thermal: ThermalFigures,
        true_position: OrbitSource,
    ) -> None:
        """Start from `state`, as loaded from disk or fresh."""
        self._state = state
        self._figures = figures
        self._attitude = attitude
        self._thermal = thermal
        self._true_position = true_position
        self._loads = NOMINAL
        self._faults = FaultEffects()
        self._actuators = AT_REST

    def switch(self, loads: Loads) -> None:
        """Take the Onboard Software's switches; they apply from the last `advance_to` on.

        The wheels' speeds and the magnetorquers' dipoles come from the attitude and the actuators.
        """
        self._loads = loads

    def take_faults(self, faults: FaultEffects) -> None:
        """Change the physics as Faults do, from the last `advance_to` on; only a run does this.

        A cell lost takes its share of the stored energy with it, so State of charge holds. A
        cell given back adds capacity but no energy.
        """
        lost = faults.capacity_scale / self._faults.capacity_scale
        if lost < 1:
            self._state = replace(self._state, energy_wh=self._state.energy_wh * lost)
        if faults.seized_wheel is not None and faults.seized_wheel != self._faults.seized_wheel:
            self._state = replace(
                self._state,
                attitude=_seized(self._state.attitude, self._attitude, faults.seized_wheel),
            )
        self._faults = faults

    def actuate(self, actuators: Actuators) -> None:
        """Take the ADCS's actuator commands; they hold from the last `advance_to` on."""
        self._actuators = actuators

    @property
    def attitude_figures(self) -> AttitudeFigures:
        """The figures the attitude is propagated with."""
        return self._attitude

    @property
    def state(self) -> OnboardState:
        """The onboard state as of the last `advance_to`."""
        return self._state

    def true_state(self, utc: datetime) -> TemeState | None:
        """Return the TEME position and velocity, or None with no element set or when SGP4 fails."""
        orbit = self._true_position.orbit(utc)
        if orbit is None:
            return None
        try:
            return orbit.state_at(utc)
        except PropagationError:
            logger.exception("Can't propagate to %s", utc.isoformat())
            return None

    def eclipses_between(self, start: datetime, end: datetime) -> list[Eclipse] | None:
        """Return the eclipses between `start` and `end`; None without an orbit or a propagation."""
        orbit = self._true_position.orbit(end)
        if orbit is None:
            return None
        try:
            return find_eclipses(orbit, start=start, end=end)
        except PropagationError:
            logger.exception("Can't propagate between %s and %s", start, end)
            return None

    def advance_to(
        self,
        now: datetime,
        *,
        eclipses: Sequence[Eclipse] | None = None,
        settled: AttitudeState | None = None,
    ) -> None:
        """Bring the battery, the attitude and the temperatures forward to `now`.

        Without an orbit no field acts, and the Earth neither lights nor warms the spacecraft.

        `eclipses`, when given, are ones found already over a span that covers this one, so a
        catch-up through hours of steps searches for them only once. `settled`, when given, is the
        attitude at `now`, set instead of propagated, as the catch-up does.

        The array's angle to the Sun and the wheels' speeds hold over the advance: the attitude's
        at `start`, or the settled one's. That is a second live, and a step of the catch-up. The
        catch-up doesn't simulate dumps, so its magnetorquers count as off. The temperatures take
        steps of at most `THERMAL_STEP`, each in what the spacecraft sees at its start.
        """
        start = self._state.at
        if now <= start:
            return
        held = settled or self._state.attitude
        sun_angle = _sun_angle_rad(held, start)
        loads = replace(
            self._faults.loads(self._loads),
            wheel_speed_rad_s=held.wheel_speed_rad_s,
            dipole_am2=ZERO if settled else self._actuators.dipole_am2,
        )
        attitude = settled or self._propagated(start, now)
        orbit = self._true_position.orbit(now)
        energy_wh = self._state.energy_wh
        if orbit is not None:
            try:
                if eclipses is None:
                    eclipses = find_eclipses(orbit, start=start, end=now)
                eclipses = [e for e in eclipses if e.exit > start and e.entry < now]
                energy_wh = advance_through(
                    energy_wh,
                    self._faults.figures(self._figures),
                    start=start,
                    end=now,
                    eclipses=eclipses,
                    loads=loads,
                    sun_angle_rad=sun_angle,
                )
            except PropagationError:
                logger.exception("Can't propagate between %s and %s", start, now)
        temperatures = self._state.temperatures
        cursor = start
        while cursor < now:
            step_end = min(cursor + THERMAL_STEP, now)
            temperatures = step(
                temperatures,
                self._thermal,
                *self._thermal_inputs(held, cursor, loads),
                seconds=(step_end - cursor).total_seconds(),
            )
            cursor = step_end
        self._state = replace(
            self._state,
            energy_wh=energy_wh,
            at=now,
            attitude=attitude,
            temperatures=temperatures,
        )

    def _thermal_inputs(
        self, attitude: AttitudeState, utc: datetime, loads: Loads
    ) -> tuple[Surroundings, Heating]:
        """Return what the spacecraft sees at `utc`, and where its electrical power goes."""
        q = attitude.quaternion
        sun = sun_position(utc)
        true_state = self.true_state(utc)
        if true_state is None:
            surroundings = Surroundings(
                sun_direction=to_body(q, unit(_tuple(sun))), sunlit=True, nadir_direction=None
            )
        else:
            position = _tuple(true_state.position_km)
            up, toward_sun = unit(position), unit(_tuple(sun))
            surroundings = Surroundings(
                sun_direction=to_body(q, toward_sun),
                sunlit=not shadow(true_state.position_km, sun).in_eclipse,
                nadir_direction=to_body(q, scale(up, -1)),
                earth_ratio=EARTH_RADIUS_KM / norm(position),
                sun_height=max(0.0, dot(up, toward_sun)),
            )
        figures = self._faults.figures(self._figures)
        subsystems = figures.subsystem_loads(loads)
        generation = figures.generation_w(_sun_angle_rad(attitude, utc))
        return surroundings, Heating(
            solar_input_w=generation if surroundings.sunlit else 0.0,
            # The S-band transmitter sits on the onboard computer's board, so its heat is there.
            onboard_computer_w=subsystems.onboard_computer_w + subsystems.sband_w,
            heater_w=subsystems.heater_w,
            rest_w=subsystems.bus_load_w
            - subsystems.onboard_computer_w
            - subsystems.sband_w
            - subsystems.heater_w,
        )

    def _propagated(self, start: datetime, end: datetime) -> AttitudeState:
        """Propagate the attitude from `start` to `end` in the field at `start`.

        The field moves with the orbit by about a degree a minute, so holding it over a tick costs
        nothing worth having.
        """
        true_state = self.true_state(start)
        field = ZERO
        if true_state is not None:
            field_nt = dipole_field(true_state.position_km, start)
            field = (field_nt.x * NANOTESLA, field_nt.y * NANOTESLA, field_nt.z * NANOTESLA)
        return propagate(
            self._state.attitude,
            self._attitude,
            self._faults.actuators(self._actuators),
            field_t=field,
            seconds=(end - start).total_seconds(),
        )

    def readings(self) -> SensorReadings:
        """Return every sensor's reading at the time of the last `advance_to`."""
        utc = self._state.at
        power = self.power_readings()
        attitude = self._state.attitude
        q = attitude.quaternion
        sun = to_body(q, unit(_tuple(sun_position(utc))))
        true_state = self.true_state(utc)
        field, nadir, velocity, orbit_rate = ZERO, None, None, 0.0
        sight, position, moving = None, None, None
        if true_state is not None:
            sight = imager_sight(true_state, q, utc)
            position = _tuple(true_state.position_km)
            moving = _tuple(true_state.velocity_km_per_s)
            field = to_body(q, scale(_tuple(dipole_field(true_state.position_km, utc)), NANOTESLA))
            nadir = to_body(q, scale(unit(position), -1))
            velocity = to_body(q, unit(moving))
            orbit_rate = norm(cross(position, moving)) / norm(position) ** 2
        return SensorReadings(
            state_of_charge_pct=power.state_of_charge_pct,
            battery_voltage_v=power.battery_voltage_v,
            battery_current_a=power.battery_current_a,
            solar_input_w=power.solar_input_w,
            solar_array_current_a=power.solar_array_current_a,
            bus_load_w=power.bus_load_w,
            onboard_computer_load_w=power.onboard_computer_load_w,
            adcs_load_w=power.adcs_load_w,
            uhf_radio_load_w=power.uhf_radio_load_w,
            heater_load_w=power.heater_load_w,
            sband_load_w=power.sband_load_w,
            body_rate_rad_s=attitude.body_rate_rad_s,
            magnetic_field_t=field,
            sun_direction=sun,
            nadir_direction=nadir,
            velocity_direction=velocity,
            orbit_rate_rad_s=orbit_rate,
            quaternion=q,
            wheel_speed_rad_s=attitude.wheel_speed_rad_s,
            temperatures=self._state.temperatures,
            imager_sight=sight,
            position_km=position,
            velocity_km_per_s=moving,
            sidereal_angle_rad=greenwich_mean_sidereal_time(utc),
        )

    def imager_axis(self) -> Vec3:
        """Where -Z points at the last `advance_to`, in TEME: the imager's and S-band's axis."""
        return to_inertial(self._state.attitude.quaternion, IMAGER_AXIS)

    def power_readings(self) -> PowerReadings:
        """Return the power sensors' readings at the time of the last `advance_to`.

        Without a position the spacecraft can't tell sunlight from eclipse, and reads as sunlit.
        """
        utc = self._state.at
        true_state = self.true_state(utc)
        sunlit = (
            true_state is None or not shadow(true_state.position_km, sun_position(utc)).in_eclipse
        )
        attitude = self._state.attitude
        loads = replace(
            self._faults.loads(self._loads),
            wheel_speed_rad_s=attitude.wheel_speed_rad_s,
            dipole_am2=self._actuators.dipole_am2,
        )
        return readings(
            self._state.energy_wh,
            self._faults.figures(self._figures),
            sunlit=sunlit,
            loads=loads,
            sun_angle_rad=_sun_angle_rad(attitude, utc),
        )

    def count_downlink(self, packets: int, *, dumped: bool = False) -> None:
        """Count one Frame sent, carrying `packets` packets; `dumped` for the dump channel's."""
        self._state = replace(
            self._state,
            frames_sent=self._state.frames_sent + 1,
            dump_frames_sent=self._state.dump_frames_sent + int(dumped),
            packets_sent=self._state.packets_sent + packets,
        )


def imager_sight(true_state: TemeState, q: Quaternion, utc: datetime) -> ImagerSight | None:
    """Return where -Z meets the ground at `utc`, with the attitude `q`; None if it misses."""
    look = teme_to_earth_fixed(Vector(*to_inertial(q, IMAGER_AXIS)), utc)
    point = ground_point(teme_state_to_earth_fixed(true_state, utc), look)
    if point is None:
        return None
    return ImagerSight(
        latitude_deg=point.position.latitude_deg,
        longitude_deg=point.position.longitude_deg,
        slant_range_km=point.slant_range_km,
        heading_deg=point.heading_deg,
    )


def _seized(attitude: AttitudeState, figures: AttitudeFigures, axis: int) -> AttitudeState:
    """Return the attitude just after wheel `axis` seizes: its momentum is now the body's.

    The wheel stops against the body at once, so the angular momentum it held, J·ω, turns the
    body about that axis by J·ω / I.
    """
    wheel_momentum = figures.wheel_inertia_kg_m2 * attitude.wheel_speed_rad_s[axis]
    rate = list(attitude.body_rate_rad_s)
    rate[axis] += wheel_momentum / figures.inertia_kg_m2[axis]
    wheels = list(attitude.wheel_speed_rad_s)
    wheels[axis] = 0.0
    return replace(
        attitude,
        body_rate_rad_s=(rate[0], rate[1], rate[2]),
        wheel_speed_rad_s=(wheels[0], wheels[1], wheels[2]),
    )


def _sun_angle_rad(attitude: AttitudeState, utc: datetime) -> float:
    """Return the Sun's angle to the arrays' normal, the way their cells face."""
    return angle_between(ARRAYS_AXIS, to_body(attitude.quaternion, unit(_tuple(sun_position(utc)))))


def _tuple(vector: Vector) -> Vec3:
    return (vector.x, vector.y, vector.z)
