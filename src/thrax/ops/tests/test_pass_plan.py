"""The Pass plan: points that can be summed on paper, and contact as the stations will give it."""

from datetime import UTC, datetime, timedelta

import pytest

from thrax.ops.pass_plan import (
    Need,
    PassPlan,
    PlannedPass,
    StationAbility,
    WantedStation,
    propose,
)

NOON = datetime(2026, 12, 22, 12, tzinfo=UTC)
A, B, C = 1, 2, 3
STATIONS = {
    "full": StationAbility(can_transmit=True, has_sband=True),
    "deaf": StationAbility(can_transmit=False, has_sband=False),
}


def _at(minutes: float) -> datetime:
    return NOON + timedelta(minutes=minutes)


def _pass(
    spacecraft: int, aos: float, los: float, *, elevation: float = 45, station: str = "full"
) -> PlannedPass:
    return PlannedPass(
        spacecraft=spacecraft,
        pass_id=f"{station}-{aos}",
        station_id=station,
        aos=_at(aos),
        los=_at(los),
        max_elevation_deg=elevation,
    )


def _wanted(
    first: PlannedPass, second: PlannedPass, *, chosen: int | None = None, begun: bool = False
) -> WantedStation:
    return WantedStation(
        id=f"{first.spacecraft}{first.pass_id}-{second.spacecraft}{second.pass_id}",
        first=first,
        second=second,
        chosen=chosen,
        begun=begun,
        stands=chosen or first.spacecraft,
    )


def _need(**changes: object) -> Need:
    heard_lately = Need(
        priority="NORMAL",
        commands_wait=False,
        downlinks_wait=False,
        last_contact=NOON,
        watchdog_runs_out_at=None,
    )
    return heard_lately.model_copy(update=changes)


def _plan(
    passes: list[PlannedPass], wanted: list[WantedStation], needs: dict[int, Need] | None = None
) -> PassPlan:
    spacecraft = {each.spacecraft for each in passes}
    return propose(
        now=NOON,
        passes=passes,
        wanted=wanted,
        needs={each: _need() for each in spacecraft} | (needs or {}),
        stations=STATIONS,
    )


def test_the_points_add_up_as_on_paper() -> None:
    # A: Normal 20, a Command waits 15, 3 h without contact 0, 10 x 45/90 + 5 x 8/10 = 9: 44.
    # B: High 40, nothing waits 0, 8 h without contact 5 x 2 = 10, 10 x 27/90 + 5 = 8: 58.
    a, b = _pass(A, 60, 68, elevation=45), _pass(B, 64, 76, elevation=27)

    plan = _plan(
        [a, b],
        [_wanted(a, b)],
        {
            A: _need(commands_wait=True, last_contact=_at(60 - 180)),
            B: _need(priority="HIGH", last_contact=_at(64 - 480)),
        },
    )

    [decision] = plan.conflicts
    parts = [
        (each.points.priority, each.points.waiting, each.points.without_contact)
        for each in decision.passes
    ]
    assert parts == [(20, 15, 0), (40, 0, 10)]
    assert [each.points.quality for each in decision.passes] == [9, 8]
    assert [each.points.total for each in decision.passes] == [44, 58]
    assert (decision.gets_the_station, decision.decided_by) == (B, "points")


def test_with_equal_points_the_pass_that_began_first_gets_the_station() -> None:
    a, b = _pass(A, 60, 70), _pass(B, 64, 74)

    [decision] = _plan([a, b], [_wanted(a, b)]).conflicts

    assert decision.gets_the_station == A


@pytest.mark.parametrize(("hours", "points"), [(5, 0), (6, 0), (7, 5), (12, 30), (40, 30)])
def test_time_without_contact_counts_from_6_hours_and_is_full_at_12(
    hours: float, points: float
) -> None:
    a, b = _pass(A, 60, 70), _pass(B, 64, 74)

    [decision] = _plan(
        [a, b], [_wanted(a, b)], {A: _need(last_contact=_at(60) - timedelta(hours=hours))}
    ).conflicts

    assert decision.passes[0].points.without_contact == points


def test_a_watchdog_close_to_running_out_counts_only_where_a_command_can_go_up() -> None:
    soon = _need(watchdog_runs_out_at=_at(64 + 11 * 60))
    for station, points in (("full", 30), ("deaf", 0)):
        a, b = _pass(A, 60, 70, station=station), _pass(B, 64, 74, station=station)
        [decision] = _plan([a, b], [_wanted(a, b)], {B: soon}).conflicts
        assert decision.passes[1].points.without_contact == points


def test_what_waits_counts_until_a_pass_that_can_carry_it() -> None:
    needs = {A: _need(commands_wait=True, downlinks_wait=True)}
    a, b = _pass(A, 60, 70), _pass(B, 64, 74)
    a_later, b_later = _pass(A, 160, 170), _pass(B, 164, 174)
    a_deaf = _pass(A, 20, 30, station="deaf")

    first, second = _plan(
        [a_deaf, a, b, a_later, b_later], [_wanted(a, b), _wanted(a_later, b_later)], needs
    ).conflicts

    assert first.passes[0].points.waiting == 25
    assert second.passes[0].points.waiting == 0


def test_a_choice_by_hand_and_an_overlap_already_begun_are_kept() -> None:
    a, b = _pass(A, 60, 70), _pass(B, 64, 74)
    high = {A: _need(priority="HIGH")}

    [by_hand] = _plan([a, b], [_wanted(a, b, chosen=B)], high).conflicts
    [begun] = _plan([a, b], [_wanted(a, b, begun=True)], {B: _need(priority="HIGH")}).conflicts

    assert (by_hand.gets_the_station, by_hand.decided_by) == (B, "hand")
    assert (begun.gets_the_station, begun.decided_by) == (A, "begun")


def test_the_one_left_out_keeps_the_rest_of_its_pass() -> None:
    a, b = _pass(A, 60, 70), _pass(B, 64, 76)

    plan = _plan([a, b], [_wanted(a, b)], {B: _need(priority="HIGH")})

    served = {each.spacecraft: each.served for each in plan.passes}
    assert [(span.start, span.end) for span in served[A]] == [(_at(60), _at(64))]
    assert [(span.start, span.end) for span in served[B]] == [(_at(64), _at(76))]
    contact = {each.spacecraft: each for each in plan.spacecraft}
    assert (contact[A].first_to_arrive.minutes, contact[A].planned.minutes) == (10, 4)
    assert (contact[B].first_to_arrive.minutes, contact[B].planned.minutes) == (6, 12)


def test_three_in_view_at_once_leave_the_station_with_the_most_points() -> None:
    a, b, c = _pass(A, 60, 75), _pass(B, 62, 78), _pass(C, 64, 80)
    needs = {A: _need(priority="LOW"), B: _need(priority="HIGH")}

    plan = _plan([a, b, c], [_wanted(a, b), _wanted(a, c), _wanted(b, c)], needs)

    minutes = {each.spacecraft: each.planned.minutes for each in plan.spacecraft}
    assert minutes == {A: 2, B: 16, C: 2}


def test_the_longest_time_without_contact_runs_from_now_to_the_end_of_the_day() -> None:
    a_first, a_last = _pass(A, 60, 70), _pass(A, 300, 310)

    [contact] = _plan([a_first, a_last], []).spacecraft

    assert contact.planned.passes == 2
    assert contact.planned.longest_gap_h == round((24 * 60 - 310) / 60, 1)


def test_a_moment_of_contact_is_no_pass() -> None:
    [contact] = _plan([_pass(A, 60, 60.5)], []).spacecraft

    assert (contact.planned.passes, contact.planned.minutes) == (0, 0)
