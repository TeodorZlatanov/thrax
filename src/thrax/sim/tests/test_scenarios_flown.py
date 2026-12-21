"""The shipped Scenarios flown in the physics: what each Fault does, left alone and answered."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml
from pydantic import TypeAdapter

from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import AdcsMode
from thrax.sim.catch_up import catch_up
from thrax.sim.downlink import Downlink
from thrax.sim.faults import FaultSettings, ScheduledFault, in_force
from thrax.sim.flight import onboard_software_from, spacecraft_from
from thrax.sim.housekeeping import HeaterState, Housekeeping, OnboardMode
from thrax.sim.scenario_app import StartState, start_state
from thrax.sim.tests.recorded_adcs import ADCS_MODE_SUN
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

SCENARIOS = Path(__file__).parents[4] / "operations/scenarios"
WARN_PCT = 40
"""State of charge's WARN limit."""


class Run:
    """A Scenario begun as `ops` loads it, with its Faults set by hand."""

    def __init__(self, folder: Path, scenario_id: str) -> None:
        self.file = yaml.safe_load((SCENARIOS / f"{scenario_id}.yaml").read_text())
        start = self.file["start"]
        elements = json.loads((SCENARIOS / "element-sets" / start.pop("element_set")).read_text())[
            "element_set"
        ]
        store_recorded_element_set(folder, elements)
        model = load_spacecraft_model()
        begun = StartState(element_set=elements, **start)
        self.epoch: datetime = begun.epoch
        state = start_state(begun, model)
        self.spacecraft = spacecraft_from(state, model, TruePosition(ElementSetStore(folder)))
        self.software = onboard_software_from(state, model, live_mission_start=self.epoch)
        self.downlink = Downlink(self.spacecraft, self.software, lambda _: None)
        self.faults: list[ScheduledFault] = []

    @property
    def now(self) -> datetime:
        return self.spacecraft.state.at

    def skip_to(self, hours: float) -> None:
        """Bring the run to `hours` after its start through the catch-up."""
        catch_up(self.spacecraft, self.software, self.epoch + timedelta(hours=hours))

    def fly(self, seconds: int) -> None:
        for _ in range(seconds):
            self.downlink.transmit(self.now + timedelta(seconds=1))

    def bring_in(self, fault: dict) -> None:
        """Bring in the file's `fault` now, beside those already in."""
        settings = {
            key: value for key, value in fault.items() if key not in ("window", "recovered_when")
        }
        self.faults.append(
            ScheduledFault(
                id=len(self.faults) + 1,
                fault=TypeAdapter(FaultSettings).validate_python(settings),
                onset=self.now,
            )
        )
        self.spacecraft.take_faults(in_force(self.faults, self.now))

    def recorded_since(self, at: datetime) -> list[tuple[datetime, Housekeeping]]:
        store = self.software.state.store
        return [(each.onboard_time, each.sample) for each in store if each.onboard_time > at]

    def pointing_error_deg(self) -> float:
        self.software.record(self.now, self.spacecraft.readings())
        return self.software.state.store[-1].sample.pointing_error_deg


@pytest.mark.parametrize("edge", [0, 1])
def test_wheel_trouble_loses_nadir_and_sun_holds_on_the_magnetorquers(tmp_path, edge):
    run = Run(tmp_path, "wheel-trouble")
    [fault] = run.file["faults"]
    run.skip_to(fault["window"][edge])
    run.fly(60)
    run.bring_in(fault)

    errors = []
    for _ in range(60):
        run.fly(10)
        errors.append(run.pointing_error_deg())
    lost = max(errors) > 5
    run.software.receive(ADCS_MODE_SUN, run.now)
    run.fly(1800)
    held = []
    for _ in range(30):
        run.fly(60)
        held.append(run.pointing_error_deg())

    assert lost
    assert run.software.state.adcs_mode is AdcsMode.SUN
    assert max(held) < fault["recovered_when"]["max"]


def crunched(folder: Path, cell_h: float, array_h: float) -> Run:
    """Power crunch with both Faults in, at the hours given."""
    run = Run(folder, "power-crunch")
    cell, array = run.file["faults"]
    run.skip_to(cell_h)
    run.bring_in(cell)
    run.skip_to(array_h)
    run.bring_in(array)
    return run


def power_crunch_onsets() -> list[tuple[float, float]]:
    cell, array = yaml.safe_load((SCENARIOS / "power-crunch.yaml").read_text())["faults"]
    return [(cell_h, array_h) for cell_h in cell["window"] for array_h in array["window"]]


@pytest.mark.parametrize(("cell_h", "array_h"), power_crunch_onsets())
def test_power_crunch_passes_40_percent_within_its_day_and_sun_then_keeps_it_from_safe_mode(
    tmp_path, cell_h, array_h
):
    run = crunched(tmp_path, cell_h, array_h)
    length_h = run.file["length_hours"]
    hour = array_h
    while run.spacecraft.power_readings().state_of_charge_pct >= WARN_PCT:
        hour += 0.25
        assert hour <= length_h, "left alone, it never passed 40%"
        run.skip_to(hour)

    # Measured: 18.3 to 21.6 hours in. Then the Operator sends SUN.
    run.software.receive(ADCS_MODE_SUN, run.now)
    answered = run.now
    run.skip_to(hour + 12)

    assert run.software.state.safe_since is None
    after = [sample.state_of_charge_pct for _, sample in run.recorded_since(answered)]
    # Measured: SUN about breaks even, from 30% as an eclipse ends back to 44% before the next.
    assert min(after) > 25
    assert max(after[-95:]) > WARN_PCT


@pytest.mark.parametrize("scenario_id", ["quiet-day", "silent-pass", "cold-night"])
def test_a_scenario_that_isnt_about_power_flies_to_its_end_healthy(tmp_path, scenario_id):
    run = Run(tmp_path, scenario_id)
    for fault in run.file["faults"]:
        run.skip_to(fault["window"][0])
        for drawn in fault.get("one_of", [fault]):
            run.bring_in(drawn)
    run.skip_to(run.file["length_hours"])

    since = run.recorded_since(run.epoch)
    assert run.software.state.mode is OnboardMode.NOMINAL
    assert min(sample.state_of_charge_pct for _, sample in since) > WARN_PCT


@pytest.mark.parametrize("edge", [0, 1])
def test_cold_nights_battery_stays_below_0_while_the_heater_says_on_and_draws_nothing(
    tmp_path, edge
):
    run = Run(tmp_path, "cold-night")
    [fault] = run.file["faults"]
    run.skip_to(fault["window"][edge])
    run.bring_in(fault)
    # The sample at the onset itself was read before it, and the onboard clock runs a hair fast.
    onset = run.now + timedelta(seconds=1)
    run.skip_to(run.file["length_hours"])

    since = run.recorded_since(onset)
    cold = [at for at, sample in since if sample.battery_temperature_c < 0]
    # Measured: back at 0 °C after 1.8 to 2.0 hours, against 0.6 with the heater working.
    assert max(cold) - run.epoch > timedelta(hours=1.5)
    said_on = [sample for _, sample in since if sample.heater is HeaterState.ON]
    assert len(said_on) > 0.9 * len(since)
    assert {sample.heater_load_w for sample in said_on} == {0.0}


def test_a_working_heater_brings_the_battery_over_0_within_the_hour(tmp_path):
    run = Run(tmp_path, "cold-night")
    run.skip_to(1)

    cold = [at for at, s in run.recorded_since(run.epoch) if s.battery_temperature_c < 0]
    assert max(cold) - run.epoch < timedelta(minutes=45)


def one_of_anything(kind: str) -> dict:
    drawn = yaml.safe_load((SCENARIOS / "anything-can-happen.yaml").read_text())["faults"]
    return next(each for each in drawn[0]["one_of"] if each["kind"] == kind)


@pytest.mark.parametrize("onset_h", [1, 6])
def test_anythings_lost_string_shows_in_the_solar_input_and_the_falling_charge(tmp_path, onset_h):
    run = Run(tmp_path, "anything-can-happen")
    run.skip_to(onset_h)
    run.bring_in(one_of_anything("array_string_lost"))
    at = run.now
    run.skip_to(run.file["length_hours"])

    since = run.recorded_since(at)
    orbit = timedelta(minutes=95)
    first = [s.state_of_charge_pct for t, s in since if t <= at + orbit]
    last = [s.state_of_charge_pct for t, s in since if t > run.now - orbit]
    # Two thirds of the 38.4 W the array gives on the day and night line.
    assert max(s.solar_input_w for _, s in since) == pytest.approx(25.6, abs=0.1)
    # A healthy day in NADIR gains charge from 80%; this loses some 6 points an orbit.
    assert max(last) < max(first) - 10


def test_anything_draws_no_fault_the_run_would_hide():
    drawn = yaml.safe_load((SCENARIOS / "anything-can-happen.yaml").read_text())["faults"]

    kinds = {each["kind"] for each in drawn[0]["one_of"]}
    assert kinds.isdisjoint({"battery_cell_degraded", "heater_stuck"})


def test_anythings_seized_wheel_is_the_one_wheel_trouble_seizes():
    trouble = yaml.safe_load((SCENARIOS / "wheel-trouble.yaml").read_text())["faults"][0]

    assert one_of_anything("wheel_seized")["wheel"] == trouble["wheel"] == "X"
