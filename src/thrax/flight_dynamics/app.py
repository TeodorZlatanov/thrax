"""HTTP interface of Flight Dynamics: one app for each spacecraft, and the fleet itself."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from pydantic import AwareDatetime, BaseModel

from thrax.astro.eclipse import Eclipse, find_eclipses, shadow
from thrax.astro.footprint import footprint_radius_deg
from thrax.astro.frames import (
    WGS84_EQUATORIAL_RADIUS_KM,
    GeodeticPosition,
    geodetic_position,
    spherical_position,
    teme_to_earth_fixed,
)
from thrax.astro.ground_track import ground_track, orbit_path
from thrax.astro.look_angles import compass_point, look_angles
from thrax.astro.orbital_period import semi_major_axis_from_mean_motion
from thrax.astro.passes import find_passes
from thrax.astro.propagation import PropagationError
from thrax.astro.sun import subsolar_point, sun_position
from thrax.element_sets.store import (
    BALKAN_2_CATALOGUE_NUMBER,
    ElementSetStore,
    FetchAttempt,
    StoredElementSet,
    epoch_of,
)
from thrax.fleet.hosting import fleet_app
from thrax.fleet.registry import FleetFile, FleetSpacecraft
from thrax.flight_dynamics.celestrak import CelesTrak, CelesTrakSource
from thrax.flight_dynamics.fleet import add_fleet_routes
from thrax.flight_dynamics.orbit_data import OrbitData, Staleness, next_fetch_at, staleness
from thrax.flight_dynamics.picture import (
    Moment,
    Place,
    SpacecraftShape,
    moments,
    step_s,
    sun_direction,
)
from thrax.flight_dynamics.predictions import (
    EclipseFinder,
    ImagingOpportunity,
    PassFinder,
    Prediction,
    Predictions,
    StationPass,
    illumination_over,
)
from thrax.flight_dynamics.sim_clock import ClockSource, SimClockSource, SimulatorClock
from thrax.flight_dynamics.targets import AreaOfInterest, TargetProblem, load_targets
from thrax.ground_stations.catalogue import (
    STATION_CATALOGUE_FILE,
    GroundStation,
    MaintenanceWindow,
    load_station_catalogue,
)
from thrax.ground_stations.status import window_overlapping
from thrax.pointing.rotation import Vec3
from thrax.spacecraft_model.figures import ModelName, load_spacecraft_model

TARGETS_DIRECTORY = Path(__file__).resolve().parents[3] / "operations" / "targets"
OFF_NADIR_LIMIT_DEG = load_spacecraft_model().imager.off_nadir_limit_deg.value
CHECK_EVERY = timedelta(minutes=5)
LIST_SPAN = timedelta(hours=24)
PASS_TRACK_STEP = timedelta(seconds=10)
TRACK_STEP = timedelta(seconds=30)

LookAhead = Annotated[
    int,
    Query(ge=0, le=86_400, description="Seconds past the Sim Clock time to answer for, up to 24 h"),
]

PictureSpan = Annotated[
    int, Query(ge=1, le=3600, description="Seconds ahead of the Sim Clock time, up to an hour")
]
Latitude = Annotated[float, Query(ge=-90, le=90)]
Longitude = Annotated[float, Query(ge=-180, le=180)]

MINUTES_PER_DAY = 1440

logger = logging.getLogger(__name__)


class LastAttempt(BaseModel):
    """The last request to CelesTrak."""

    at: datetime
    outcome: Literal["success", "failure"]
    message: str


class LoadedElementSet(BaseModel):
    """A Scenario run's recorded element set, as `ops` hands it over."""

    element_set: dict
    fetched_at: AwareDatetime
    source: str
    """Where it was recorded, such as the Scenario's element set file."""


class CurrentElementSet(BaseModel):
    """The element set in use, how old it is, and how the last fetch went."""

    kind: Literal["element_set"] = "element_set"
    source: Literal["CelesTrak"] = "CelesTrak"
    catalogue_number: int
    omm: dict
    """The element set itself, as CelesTrak gave it; a run from the Live state flies it."""
    epoch: datetime
    fetched_at: datetime
    age_hours: float
    staleness: Staleness
    last_attempt: LastAttempt | None
    next_fetch_at: datetime
    mean_altitude_km: float
    """The semi-major axis from the mean motion, less the Earth's equatorial radius."""
    inclination_deg: float
    eccentricity: float
    raan_deg: float
    """The right ascension of the ascending node."""
    period_min: float
    """One revolution at the element set's mean motion."""


class Picture(BaseModel):
    """The spacecraft over the next stretch, for the 3D view to draw."""

    kind: Literal["picture"] = "picture"
    sim_clock_utc: datetime
    element_set_epoch: datetime
    age_hours: float
    staleness: Staleness
    shape: SpacecraftShape
    place: Place | None
    """The place the TARGET attitudes are for, so an answer isn't taken for another place's."""
    step_s: int
    moments: list[Moment]


class NoOrbitData(BaseModel):
    """There is no element set yet; says when Thrax will try CelesTrak again."""

    kind: Literal["no_orbit_data"] = "no_orbit_data"
    last_attempt: LastAttempt | None
    next_fetch_at: datetime


class SpacecraftState(BaseModel):
    """Where the spacecraft is predicted to be `offset_s` after the current Sim Clock time."""

    kind: Literal["spacecraft_state"] = "spacecraft_state"
    sim_clock_utc: datetime
    offset_s: int
    clock_source: ClockSource
    latitude_deg: float
    longitude_deg: float
    altitude_km: float
    speed_km_per_s: float
    sunlit: bool
    element_set_epoch: datetime
    footprint_radius_deg: float
    subsolar_latitude_deg: float
    subsolar_longitude_deg: float


class NoOrbitDataState(NoOrbitData):
    """The state before any element set: when Thrax will retry, and where the Sun is overhead."""

    sim_clock_utc: datetime
    offset_s: int
    subsolar_latitude_deg: float
    subsolar_longitude_deg: float


class NoOrbitPicture(NoOrbitData):
    """What can be drawn without an element set: the spacecraft as measured, and the Sun."""

    kind: Literal["no_orbit_data"] = "no_orbit_data"
    sim_clock_utc: datetime
    shape: SpacecraftShape
    sun_direction: Vec3


class StationCatalogue(BaseModel):
    """The ground stations, as read from the catalogue at start."""

    stations: list[GroundStation]


class TrackPoint(BaseModel):
    """A point of the ground track: where the spacecraft is overhead at that time."""

    utc: datetime
    latitude_deg: float
    longitude_deg: float


class OrbitPathPoint(BaseModel):
    """A point of the orbit path, with the Earth held still at the track's time."""

    latitude_deg: float
    longitude_deg: float
    altitude_km: float


class EclipseSummary(BaseModel):
    """One eclipse: when the spacecraft goes into the Earth's shadow and comes out."""

    entry: datetime
    exit: datetime
    duration_s: float


class Track(BaseModel):
    """Where the spacecraft has been and will go: one orbit either side, and the orbit's ring."""

    kind: Literal["track"] = "track"
    sim_clock_utc: datetime
    offset_s: int
    computed_for_utc: datetime
    element_set_epoch: datetime
    step_s: int
    ground_track: list[TrackPoint]
    orbit_path: list[OrbitPathPoint]
    # The eclipses over the ground track's span, cut at its ends.
    eclipses: list[EclipseSummary]


class StationLookAngles(BaseModel):
    """The spacecraft as one station sees it, and whether it is above that station's mask."""

    station_id: str
    elevation_deg: float
    azimuth_deg: float
    azimuth_compass: str
    range_km: float
    above_mask: bool


class LookAnglesNow(BaseModel):
    """The spacecraft from every station at the Sim Clock time."""

    kind: Literal["look_angles"] = "look_angles"
    sim_clock_utc: datetime
    element_set_epoch: datetime
    stations: list[StationLookAngles]


class IlluminationChangeModel(BaseModel):
    """An eclipse entry (`sunlit` false) or exit (`sunlit` true) during a pass."""

    utc: datetime
    sunlit: bool


class PassSummary(BaseModel):
    """One pass as the pass panel lists it; azimuths in degrees clockwise from north.

    `maintenance` is the first window of the station's that the pass overlaps at all, or None.
    """

    id: str
    station_id: str
    aos: datetime
    los: datetime
    duration_s: float
    max_elevation_deg: float
    max_elevation_utc: datetime
    aos_azimuth_deg: float
    aos_compass: str
    los_azimuth_deg: float
    los_compass: str
    sunlit_at_aos: bool
    illumination_changes: list[IlluminationChangeModel]
    maintenance: MaintenanceWindow | None
    sband: bool
    """An S-band Pass: its station can receive S-band, so an Image can come down."""


class StationNextPass(BaseModel):
    """A station's first pass after the listed 24 hours, None if none within the prediction."""

    station_id: str
    next_pass: PassSummary | None


class PassList(BaseModel):
    """The passes still to end within 24 hours of the Sim Clock time, soonest AOS first."""

    kind: Literal["passes"] = "passes"
    sim_clock_utc: datetime
    element_set_epoch: datetime
    passes: list[PassSummary]
    after_24_hours: list[StationNextPass]


class Targets(BaseModel):
    """The Areas of Interest read at start, and the files that aren't one."""

    areas: list[AreaOfInterest]
    problems: list[TargetProblem]


class OpportunitySummary(BaseModel):
    """One Imaging Opportunity: the window, its best moment, and how the place looks then."""

    id: str
    area_id: str
    start: datetime
    end: datetime
    best_at: datetime
    off_nadir_deg: float
    sun_elevation_deg: float


class OpportunityList(BaseModel):
    """Every Imaging Opportunity still to end, in the 7 days ahead, soonest best moment first."""

    kind: Literal["opportunities"] = "opportunities"
    sim_clock_utc: datetime
    element_set_epoch: datetime
    off_nadir_limit_deg: float
    opportunities: list[OpportunitySummary]


def _opportunity_summary(each: ImagingOpportunity) -> OpportunitySummary:
    return OpportunitySummary(
        id=each.id,
        area_id=each.area.id,
        start=each.start,
        end=each.end,
        best_at=each.best_at,
        off_nadir_deg=each.off_nadir_deg,
        sun_elevation_deg=each.sun_elevation_deg,
    )


class SkyPathPoint(BaseModel):
    """Where the spacecraft is in the station's sky at that time; azimuth clockwise from north."""

    utc: datetime
    azimuth_deg: float
    elevation_deg: float


class PassDetail(PassSummary):
    """One pass from AOS to LOS: its ground track for the globe, its sky path for the sky plot."""

    kind: Literal["pass"] = "pass"
    ground_track: list[TrackPoint]
    sky_path: list[SkyPathPoint]


class EclipseList(BaseModel):
    """Eclipses from the latest prediction around the Sim Clock time, soonest first."""

    kind: Literal["eclipses"] = "eclipses"
    sim_clock_utc: datetime
    element_set_epoch: datetime
    eclipses: list[EclipseSummary]


class PredictionsComputing(BaseModel):
    """The first prediction of passes and eclipses is still running."""

    kind: Literal["computing"] = "computing"
    sim_clock_utc: datetime


def _pass_summary(station_pass: StationPass, prediction: Prediction) -> PassSummary:
    found = station_pass.found
    sunlit_at_aos, changes = illumination_over(found.aos, found.los, prediction.eclipses)
    return PassSummary(
        id=station_pass.id,
        station_id=station_pass.station.id,
        aos=found.aos,
        los=found.los,
        duration_s=(found.los - found.aos).total_seconds(),
        max_elevation_deg=found.max_elevation_deg,
        max_elevation_utc=found.max_elevation_utc,
        aos_azimuth_deg=found.aos_azimuth_deg,
        aos_compass=compass_point(found.aos_azimuth_deg),
        los_azimuth_deg=found.los_azimuth_deg,
        los_compass=compass_point(found.los_azimuth_deg),
        sunlit_at_aos=sunlit_at_aos,
        illumination_changes=[
            IlluminationChangeModel(utc=change.utc, sunlit=change.sunlit) for change in changes
        ],
        maintenance=window_overlapping(station_pass.station, found.aos, found.los),
        sband=station_pass.station.has_sband,
    )


def _eclipse_summary(eclipse: Eclipse) -> EclipseSummary:
    return EclipseSummary(
        entry=eclipse.entry,
        exit=eclipse.exit,
        duration_s=(eclipse.exit - eclipse.entry).total_seconds(),
    )


def _last_attempt_model(attempt: FetchAttempt | None) -> LastAttempt | None:
    if attempt is None:
        return None
    return LastAttempt(at=attempt.at, outcome=attempt.outcome, message=attempt.message)


def create_app(
    *,
    celestrak: CelesTrakSource | None,
    store_folder: Path,
    sim_clock: SimClockSource,
    check_every: timedelta = CHECK_EVERY,
    station_catalogue: Path = STATION_CATALOGUE_FILE,
    pass_finder: PassFinder = find_passes,
    eclipse_finder: EclipseFinder = find_eclipses,
    targets_directory: Path = TARGETS_DIRECTORY,
    scenario: bool = False,
    catalogue_number: int = BALKAN_2_CATALOGUE_NUMBER,
    model: ModelName = "6U",
    has_imager: bool = True,
) -> FastAPI:
    """Build one spacecraft's Flight Dynamics: its CelesTrak source, element sets and Sim Clock.

    On start it fetches if the rate limit allows, and then re-checks every `check_every`. Pass and
    eclipse predictions start in the background after that, and are checked on the same beat. A bad
    station catalogue raises StationCatalogueError here, so the service never runs with it.

    With no `celestrak` it never fetches. Its `scenario` form, a Scenario run's, adds the
    `/instructor/` endpoint through which `ops` hands it the run's recorded element set. `model`
    and `has_imager` say how the 3D view draws the spacecraft.
    """
    shape = SpacecraftShape.of(model, has_imager=has_imager)
    stations = StationCatalogue(stations=load_station_catalogue(station_catalogue))
    areas, target_problems = load_targets(targets_directory)
    targets = Targets(areas=areas, problems=target_problems)
    orbit_data = OrbitData(
        celestrak=celestrak, store=ElementSetStore(store_folder, catalogue_number)
    )
    predictions = Predictions(
        stations.stations,
        areas=areas,
        off_nadir_limit_deg=OFF_NADIR_LIMIT_DEG,
        pass_finder=pass_finder,
        eclipse_finder=eclipse_finder,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        async def refresh() -> None:
            try:
                await asyncio.to_thread(orbit_data.refresh_if_due, sim_clock.read().utc)
            except Exception:
                # Keep serving what is stored; the attempt is on record and the next check retries.
                logger.exception("Element set refresh failed")

        async def predict() -> None:
            current = orbit_data.current
            if current is None:
                return
            try:
                await asyncio.get_running_loop().run_in_executor(
                    predictor,
                    predictions.update_if_due,
                    current.orbit,
                    current.element_set.epoch,
                    sim_clock.read().utc,
                )
            except Exception:
                # Keep serving the last prediction; the next check tries again.
                logger.exception("Prediction failed")

        # Its own thread, so shutdown can leave a prediction running rather than wait a second.
        predictor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prediction")
        await refresh()

        async def check_periodically() -> None:
            while True:
                await predict()
                await asyncio.sleep(check_every.total_seconds())
                await refresh()

        checker = asyncio.create_task(check_periodically())
        try:
            yield
        finally:
            checker.cancel()
            with suppress(asyncio.CancelledError):
                await checker
            predictor.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="Thrax Flight Dynamics", lifespan=lifespan)
    app.state.predictions = predictions

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    @app.get("/stations")
    def ground_stations() -> StationCatalogue:
        """Return the ground stations with the source of every value."""
        return stations

    @app.get("/targets")
    def areas_of_interest() -> Targets:
        """Return the Areas of Interest, by priority, and the files with a problem."""
        return targets

    @app.get("/imaging-opportunities")
    def imaging_opportunities() -> OpportunityList | PredictionsComputing | NoOrbitData:
        """Return the Imaging Opportunities that end after the Sim Clock time."""
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        prediction = predictions.latest
        if prediction is None:
            return PredictionsComputing(sim_clock_utc=now)
        return OpportunityList(
            sim_clock_utc=now,
            element_set_epoch=prediction.element_set_epoch,
            off_nadir_limit_deg=OFF_NADIR_LIMIT_DEG,
            opportunities=[
                _opportunity_summary(each) for each in prediction.opportunities if each.end > now
            ],
        )

    @app.get("/element-set")
    def current_element_set() -> CurrentElementSet | NoOrbitData:
        """Return the element set in use and its staleness, or when Thrax will retry CelesTrak."""
        now = sim_clock.read().utc
        attempt = orbit_data.last_attempt()
        current = orbit_data.current
        if current is None:
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        newest = current.element_set
        age = now - newest.epoch
        mean_motion = float(newest.element_set["MEAN_MOTION"])
        return CurrentElementSet(
            catalogue_number=catalogue_number,
            omm=newest.element_set,
            epoch=newest.epoch,
            fetched_at=newest.fetched_at,
            age_hours=age / timedelta(hours=1),
            staleness=staleness(age),
            last_attempt=_last_attempt_model(attempt),
            next_fetch_at=next_fetch_at(attempt, now),
            mean_altitude_km=semi_major_axis_from_mean_motion(mean_motion_rev_per_day=mean_motion)
            - WGS84_EQUATORIAL_RADIUS_KM,
            inclination_deg=float(newest.element_set["INCLINATION"]),
            eccentricity=float(newest.element_set["ECCENTRICITY"]),
            raan_deg=float(newest.element_set["RA_OF_ASC_NODE"]),
            period_min=MINUTES_PER_DAY / mean_motion,
        )

    @app.get("/spacecraft-state")
    def spacecraft_state(offset_s: LookAhead = 0) -> SpacecraftState | NoOrbitDataState:
        """Return the predicted position and speed, or when Thrax will retry CelesTrak.

        The answer is for the Sim Clock time plus `offset_s`, which previews the future while the
        clock itself runs on. Both answers say where the Sun is overhead, since the day/night
        line needs no orbit.
        """
        clock_time = sim_clock.read()
        at = clock_time.utc + timedelta(seconds=offset_s)
        sun = subsolar_point(at)
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitDataState(
                last_attempt=_last_attempt_model(attempt),
                next_fetch_at=next_fetch_at(attempt, clock_time.utc),
                sim_clock_utc=clock_time.utc,
                offset_s=offset_s,
                subsolar_latitude_deg=sun.latitude_deg,
                subsolar_longitude_deg=sun.longitude_deg,
            )
        try:
            teme = current.orbit.state_at(at)
        except PropagationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        earth_fixed = teme_to_earth_fixed(teme.position_km, at)
        position = geodetic_position(earth_fixed)
        # The footprint formula's Earth is a sphere, so its altitude is measured above the sphere.
        altitude_above_sphere = spherical_position(earth_fixed).altitude_km
        return SpacecraftState(
            sim_clock_utc=clock_time.utc,
            offset_s=offset_s,
            clock_source=clock_time.source,
            latitude_deg=position.latitude_deg,
            longitude_deg=position.longitude_deg,
            altitude_km=position.altitude_km,
            speed_km_per_s=teme.velocity_km_per_s.magnitude(),
            sunlit=not shadow(teme.position_km, sun_position(at)).in_eclipse,
            element_set_epoch=current.element_set.epoch,
            footprint_radius_deg=footprint_radius_deg(altitude_km=altitude_above_sphere),
            subsolar_latitude_deg=sun.latitude_deg,
            subsolar_longitude_deg=sun.longitude_deg,
        )

    @app.get("/track")
    def track(offset_s: LookAhead = 0) -> Track | NoOrbitData:
        """Return the ground track one orbit either side, and the orbit path, for a moment.

        The moment is the Sim Clock time plus `offset_s`.
        """
        clock_now = sim_clock.read().utc
        now = clock_now + timedelta(seconds=offset_s)
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt),
                next_fetch_at=next_fetch_at(attempt, clock_now),
            )
        steps_per_orbit = int(current.orbit.period() / TRACK_STEP)
        times = [now + TRACK_STEP * k for k in range(-steps_per_orbit, steps_per_orbit + 1)]
        try:
            under = ground_track(current.orbit, times)
            ring = orbit_path(current.orbit, at=now, step=TRACK_STEP)
            # Found over the span itself, not taken from the prediction, so they hold for any
            # preview time and before the first prediction is ready.
            in_shadow = find_eclipses(current.orbit, start=times[0], end=times[-1])
        except PropagationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return Track(
            sim_clock_utc=clock_now,
            offset_s=offset_s,
            computed_for_utc=now,
            element_set_epoch=current.element_set.epoch,
            step_s=int(TRACK_STEP.total_seconds()),
            ground_track=[
                TrackPoint(utc=when, latitude_deg=p.latitude_deg, longitude_deg=p.longitude_deg)
                for when, p in zip(times, under, strict=True)
            ],
            orbit_path=[
                OrbitPathPoint(
                    latitude_deg=p.latitude_deg,
                    longitude_deg=p.longitude_deg,
                    altitude_km=p.altitude_km,
                )
                for p in ring
            ],
            eclipses=[_eclipse_summary(each) for each in in_shadow],
        )

    @app.get("/passes")
    def passes() -> PassList | PredictionsComputing | NoOrbitData:
        """Return the passes that end after the Sim Clock time and start within 24 hours of it.

        It takes no look-ahead: the pass panel stays live during a preview. Each station's first
        pass after those 24 hours comes too, for the panel's empty message.
        """
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        prediction = predictions.latest
        if prediction is None:
            return PredictionsComputing(sim_clock_utc=now)
        list_end = now + LIST_SPAN
        listed = [
            each
            for each in prediction.passes
            if each.found.los > now and each.found.aos <= list_end
        ]
        after = {}
        for each in prediction.passes:
            if each.found.aos > list_end:
                after.setdefault(each.station.id, each)
        return PassList(
            sim_clock_utc=now,
            element_set_epoch=prediction.element_set_epoch,
            passes=[_pass_summary(each, prediction) for each in listed],
            after_24_hours=[
                StationNextPass(
                    station_id=station.id,
                    next_pass=(
                        _pass_summary(after[station.id], prediction)
                        if station.id in after
                        else None
                    ),
                )
                for station in stations.stations
            ],
        )

    @app.get("/eclipses")
    def eclipses() -> EclipseList | PredictionsComputing | NoOrbitData:
        """Return the eclipses that end after the Sim Clock time and start within 24 hours of it.

        It takes no look-ahead: the illumination badge stays live during a preview.
        """
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        prediction = predictions.latest
        if prediction is None:
            return PredictionsComputing(sim_clock_utc=now)
        list_end = now + LIST_SPAN
        return EclipseList(
            sim_clock_utc=now,
            element_set_epoch=prediction.element_set_epoch,
            eclipses=[
                _eclipse_summary(each)
                for each in prediction.eclipses
                if each.exit > now and each.entry <= list_end
            ],
        )

    @app.get("/eclipses/last-24-hours")
    def eclipses_last_24_hours() -> EclipseList | PredictionsComputing | NoOrbitData:
        """Return the eclipses that overlap the 24 hours before the Sim Clock time.

        They come from the newest element set, as no history of element sets is kept; an older
        one would move them by seconds. The Telemetry plot shades them behind its line.
        """
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        prediction = predictions.latest
        if prediction is None:
            return PredictionsComputing(sim_clock_utc=now)
        list_start = now - LIST_SPAN
        return EclipseList(
            sim_clock_utc=now,
            element_set_epoch=prediction.element_set_epoch,
            eclipses=[
                _eclipse_summary(each)
                for each in prediction.eclipses
                if each.exit > list_start and each.entry < now
            ],
        )

    @app.get("/passes/{pass_id}", responses={404: {"description": "No such pass"}})
    def one_pass(pass_id: str) -> PassDetail:
        """Return one pass from the latest prediction, its ground track and sky path every 10 s."""
        current = orbit_data.current
        prediction = predictions.latest
        listed = prediction.passes if prediction else []
        found = next((each for each in listed if each.id == pass_id), None)
        if current is None or prediction is None or found is None:
            raise HTTPException(status_code=404, detail=f"No pass {pass_id}")
        aos, los = found.found.aos, found.found.los
        steps = int((los - aos) / PASS_TRACK_STEP)
        times = [aos + PASS_TRACK_STEP * index for index in range(steps + 1)]
        if times[-1] < los:
            times.append(los)
        station = found.station.position()
        try:
            under = ground_track(current.orbit, times)
            seen = [
                look_angles(
                    station, teme_to_earth_fixed(current.orbit.state_at(when).position_km, when)
                )
                for when in times
            ]
        except PropagationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return PassDetail(
            **_pass_summary(found, prediction).model_dump(),
            ground_track=[
                TrackPoint(utc=when, latitude_deg=p.latitude_deg, longitude_deg=p.longitude_deg)
                for when, p in zip(times, under, strict=True)
            ],
            sky_path=[
                SkyPathPoint(
                    utc=when, azimuth_deg=angles.azimuth_deg, elevation_deg=angles.elevation_deg
                )
                for when, angles in zip(times, seen, strict=True)
            ],
        )

    @app.get("/look-angles")
    def look_angles_now() -> LookAnglesNow | NoOrbitData:
        """Return the elevation, azimuth and range from each station at the Sim Clock time.

        It takes no look-ahead: a pass in progress is followed live, even during a preview.
        """
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitData(
                last_attempt=_last_attempt_model(attempt), next_fetch_at=next_fetch_at(attempt, now)
            )
        try:
            teme = current.orbit.state_at(now)
        except PropagationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        spacecraft = teme_to_earth_fixed(teme.position_km, now)
        seen_from = []
        for station in stations.stations:
            angles = look_angles(station.position(), spacecraft)
            seen_from.append(
                StationLookAngles(
                    station_id=station.id,
                    elevation_deg=angles.elevation_deg,
                    azimuth_deg=angles.azimuth_deg,
                    azimuth_compass=compass_point(angles.azimuth_deg),
                    range_km=angles.range_km,
                    above_mask=angles.elevation_deg > station.elevation_mask.degrees,
                )
            )
        return LookAnglesNow(
            sim_clock_utc=now, element_set_epoch=current.element_set.epoch, stations=seen_from
        )

    @app.get("/picture")
    def picture(
        ahead_s: PictureSpan = 60,
        latitude_deg: Latitude | None = None,
        longitude_deg: Longitude | None = None,
    ) -> Picture | NoOrbitPicture:
        """Return the spacecraft from the Sim Clock time to `ahead_s` later, for the 3D view.

        With a place, each moment also has the attitude TARGET asks for to look at it. Without an
        element set there are only the shape and the Sun.
        """
        if (latitude_deg is None) != (longitude_deg is None):
            raise HTTPException(422, "A place needs both its latitude and its longitude")
        now = sim_clock.read().utc
        current = orbit_data.current
        if current is None:
            attempt = orbit_data.last_attempt()
            return NoOrbitPicture(
                last_attempt=_last_attempt_model(attempt),
                next_fetch_at=next_fetch_at(attempt, now),
                sim_clock_utc=now,
                shape=shape,
                sun_direction=sun_direction(now),
            )
        place = (
            GeodeticPosition(latitude_deg, longitude_deg, altitude_km=0.0)
            if latitude_deg is not None and longitude_deg is not None
            else None
        )
        try:
            stretch = moments(current.orbit, now, ahead_s, place)
        except PropagationError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        age = now - current.element_set.epoch
        return Picture(
            sim_clock_utc=now,
            element_set_epoch=current.element_set.epoch,
            age_hours=age / timedelta(hours=1),
            staleness=staleness(age),
            shape=shape,
            place=(
                None
                if place is None
                else Place(latitude_deg=place.latitude_deg, longitude_deg=place.longitude_deg)
            ),
            step_s=step_s(ahead_s),
            moments=list(stretch),
        )

    if scenario:

        @app.post("/instructor/element-set", status_code=204)
        def fly_element_set(loaded: LoadedElementSet, background: BackgroundTasks) -> None:
            """Predict from a run's recorded element set alone, starting at once."""
            # The Simulator was idle until this run, and the fallback clock is months from it.
            sim_clock.retry_now()
            orbit_data.fly(
                StoredElementSet(
                    element_set=loaded.element_set,
                    epoch=epoch_of(loaded.element_set),
                    fetched_at=loaded.fetched_at,
                    source_url=loaded.source,
                )
            )
            predictions.forget()
            current = orbit_data.current
            assert current is not None
            # The run's Pass windows wait on this, so it runs now rather than at the next check.
            background.add_task(
                predictions.update_if_due,
                current.orbit,
                current.element_set.epoch,
                sim_clock.read().utc,
            )

    return app


def _scenario_app() -> FastAPI:
    """Build a Scenario run's Flight Dynamics, which flies the element set ops hands it."""
    return create_app(
        celestrak=None,
        store_folder=ORBIT_DATA,
        sim_clock=SimulatorClock(
            os.environ.get("THRAX_SIM_CLOCK_URL", "http://scenario-sim:8001/clock")
        ),
        scenario=True,
    )


def _live_app() -> FastAPI:
    """Build the Flight Dynamics of every spacecraft in the fleet, which only this keeps."""
    fleet = FleetFile(ORBIT_DATA)
    simulator = os.environ.get("THRAX_SIM_URL", "http://sim:8001")
    predicted: dict[int, Predictions] = {}

    def fly(spacecraft: FleetSpacecraft) -> FastAPI:
        """Build one spacecraft's Flight Dynamics, on its own orbit and its Simulator's clock."""
        app = create_app(
            celestrak=CelesTrak(spacecraft.norad_id),
            store_folder=ORBIT_DATA,
            sim_clock=SimulatorClock(f"{simulator}/{spacecraft.norad_id}/clock"),
            catalogue_number=spacecraft.norad_id,
            model=spacecraft.model,
            has_imager=spacecraft.has_imager,
        )
        predicted[spacecraft.norad_id] = app.state.predictions
        return app

    hosting = fleet_app(
        title="Thrax Flight Dynamics",
        read_fleet=lambda: fleet.load_or_start(datetime.now(UTC)),
        build=fly,
    )
    add_fleet_routes(hosting, fleet=fleet, folder=ORBIT_DATA, predicted=predicted)
    return hosting


ORBIT_DATA = Path(os.environ.get("THRAX_ORBIT_DATA", "/var/lib/thrax/orbit-data"))
app = _scenario_app() if os.environ.get("THRAX_SCENARIO") == "1" else _live_app()
