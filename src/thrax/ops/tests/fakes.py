"""Stand-ins for what the ops service watches, set up by each test."""

from thrax.ops.stations_client import FinishedPass, InContact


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
