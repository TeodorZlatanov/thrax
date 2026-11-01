"""Areas of Interest (D25): the YAML files in `operations/targets/`, checked at start.

A file with a problem is still listed, with its first problem in words, so the Operator finds the
mistake on S15. It gets no Imaging Opportunities.
"""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from thrax.astro.frames import GeodeticPosition

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class AreaOfInterest(BaseModel):
    """A point on the ground the Operator wants Images of; its priority runs from 1, the first."""

    id: str
    name: str
    latitude_deg: float
    longitude_deg: float
    priority: int
    note: str | None = None

    def position(self) -> GeodeticPosition:
        """Where it is, on the ground."""
        return GeodeticPosition(
            latitude_deg=self.latitude_deg, longitude_deg=self.longitude_deg, altitude_km=0.0
        )


class TargetProblem(BaseModel):
    """A file in `operations/targets/` that isn't a usable Area of Interest, and why."""

    file: str
    problem: str


class _AreaFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Text
    name: Text
    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]
    priority: Annotated[int, Field(ge=1, le=3)]
    note: Text | None = None


def load_targets(directory: Path) -> tuple[list[AreaOfInterest], list[TargetProblem]]:
    """Read every `*.yaml` file in `directory`: the Areas of Interest, and the files that aren't.

    The Areas come by priority, then name. A missing directory has none.
    """
    areas: list[AreaOfInterest] = []
    problems: list[TargetProblem] = []
    for path in sorted(directory.glob("*.yaml")) if directory.is_dir() else []:
        try:
            areas.append(_load(path))
        except _Unusable as problem:
            problems.append(TargetProblem(file=path.name, problem=str(problem)))
    return sorted(areas, key=lambda area: (area.priority, area.name.lower())), problems


class _Unusable(ValueError):
    pass


def _load(path: Path) -> AreaOfInterest:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = f" at line {mark.line + 1}" if mark is not None else ""
        raise _Unusable(f"the YAML can't be read{line}") from error
    if not isinstance(raw, dict):
        raise _Unusable("the file isn't an Area of Interest")
    try:
        parsed = _AreaFile.model_validate(raw)
    except ValidationError as error:
        raise _Unusable(_first_problem(error)) from error
    if parsed.id != path.stem:
        raise _Unusable(f"its id is {parsed.id}, but the file is named {path.stem}")
    return AreaOfInterest(
        id=parsed.id,
        name=parsed.name,
        latitude_deg=parsed.latitude,
        longitude_deg=parsed.longitude,
        priority=parsed.priority,
        note=parsed.note,
    )


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"]) or "the file"
    if first["type"] == "missing":
        return f"{where} is missing"
    if first["type"] == "extra_forbidden":
        return f"{where} isn't a field an Area of Interest has"
    return f"{where}: {first['msg'][0].lower()}{first['msg'][1:]}"
