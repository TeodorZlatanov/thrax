"""Stand-ins for what the ops service watches, set up by each test."""

from datetime import datetime

from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.yamcs_client import CommandRecord


class FakeStations:
    """A Ground Station Emulator whose contact and pass log a test sets; None is unreachable."""

    def __init__(self) -> None:
        self.contact: list[InContact] | None = []
        self.passes: list[FinishedPass] | None = []

    def in_contact(self) -> list[InContact] | None:
        return self.contact

    def finished_passes(self) -> list[FinishedPass] | None:
        return self.passes


class NoStations(FakeStations):
    """An emulator with nobody in contact and nothing logged."""


class FakeYamcs:
    """A Yamcs whose command history a test sets; None is unreachable."""

    def __init__(self) -> None:
        self.commands: list[CommandRecord] | None = []
        self.held: set[str] | None = set()

    def commands_since(self, start: datetime) -> list[CommandRecord] | None:
        if self.commands is None:
            return None
        return [command for command in self.commands if command.sent_at >= start]

    def held_command_ids(self) -> set[str] | None:
        return self.held
