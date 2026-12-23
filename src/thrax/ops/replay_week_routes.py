"""The HTTP endpoints of the ESA weeks: the Operator's marks on one, and its Reveal."""

from collections.abc import Callable
from datetime import date, datetime

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from thrax.made_by import Who
from thrax.ops.replay_truth import ReplayTruthSource, TruthUnavailable
from thrax.ops.replay_weeks import (
    Mark,
    MarkOutOfWeek,
    MarkRequest,
    NoSuchMark,
    ReplayWeeks,
    Revealed,
    WeekRevealed,
    WeekSummary,
)


class ReplayWeek(BaseModel):
    """An ESA week's marks, and once it is revealed, its labels and score (null until then)."""

    week_start: date
    marks: list[Mark]
    revealed: Revealed | None


def add_replay_week_routes(
    app: FastAPI,
    *,
    weeks: ReplayWeeks,
    truth: ReplayTruthSource | None,
    now: Callable[[], datetime],
) -> None:
    """Add the endpoints of `weeks` to `app`; `now` times each mark and Reveal.

    A Reveal takes ESA's labels from `truth`; without it, every Reveal is refused.
    """

    @app.get("/replay-weeks")
    def replay_week_summaries() -> list[WeekSummary]:
        """Return each ESA week with marks or a Reveal, oldest first."""
        return weeks.summaries()

    @app.get("/replay-weeks/{week}")
    def replay_week(week: date) -> ReplayWeek:
        """Return a week's marks, and when it was revealed."""
        return ReplayWeek(
            week_start=week,
            marks=weeks.scored_marks(week),
            revealed=weeks.revealed(week),
        )

    @app.post(
        "/replay-weeks/{week}/reveal",
        responses={
            409: {"description": "The week has been revealed already"},
            503: {"description": "The replay service gave no labels"},
        },
    )
    def reveal_week(week: date, by: Who) -> ReplayWeek:
        """Reveal a week, once and for good: fetch ESA's labels, freeze the marks, and score."""
        if weeks.revealed(week) is not None:
            raise HTTPException(409, f"The week of {week} has been revealed already")
        if truth is None:
            raise HTTPException(503, "No replay service to give the labels")
        try:
            labels = truth.labels(week)
            weeks.reveal(week, labels, now(), by=by)
        except TruthUnavailable as error:
            raise HTTPException(503, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        return ReplayWeek(
            week_start=week,
            marks=weeks.scored_marks(week),
            revealed=weeks.revealed(week),
        )

    @app.post(
        "/replay-weeks/{week}/marks",
        status_code=201,
        responses={409: {"description": "The week has been revealed"}},
    )
    def add_mark(week: date, request: MarkRequest, by: Who) -> Mark:
        """Keep a mark on an ESA week, until its Reveal."""
        try:
            return weeks.add(week, request, now(), by=by)
        except MarkOutOfWeek as error:
            raise HTTPException(422, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error

    @app.put(
        "/replay-weeks/{week}/marks/{mark_id}",
        responses={404: {"description": "No such mark"}, 409: {"description": "Revealed"}},
    )
    def edit_mark(week: date, mark_id: int, request: MarkRequest) -> Mark:
        """Change a mark, until the week's Reveal."""
        try:
            return weeks.edit(week, mark_id, request, now())
        except MarkOutOfWeek as error:
            raise HTTPException(422, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        except NoSuchMark as error:
            raise HTTPException(404, str(error)) from error

    @app.delete(
        "/replay-weeks/{week}/marks/{mark_id}",
        status_code=204,
        responses={404: {"description": "No such mark"}, 409: {"description": "Revealed"}},
    )
    def remove_mark(week: date, mark_id: int) -> None:
        """Remove a mark, until the week's Reveal."""
        try:
            weeks.remove(week, mark_id)
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        except NoSuchMark as error:
            raise HTTPException(404, str(error)) from error
