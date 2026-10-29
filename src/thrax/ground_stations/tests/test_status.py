from datetime import UTC, datetime, timedelta

from thrax.ground_stations.catalogue import MaintenanceWindow, load_station_catalogue
from thrax.ground_stations.status import (
    InMaintenance,
    Online,
    station_status,
    window_overlapping,
)

START = datetime(2026, 10, 29, 14, tzinfo=UTC)
END = datetime(2026, 10, 29, 16, tzinfo=UTC)
SECOND = timedelta(seconds=1)
SERVICE = MaintenanceWindow(start=START, end=END, reason="Antenna service")
LATER = MaintenanceWindow(
    start=END + timedelta(hours=2), end=END + timedelta(hours=3), reason="Rotator check"
)
PLANA = load_station_catalogue()[0].model_copy(update={"maintenance_windows": [LATER, SERVICE]})


def test_a_station_is_online_up_to_the_start_of_a_window():
    assert station_status(PLANA, START - SECOND) == Online()


def test_a_station_is_in_maintenance_from_the_start_of_a_window():
    assert station_status(PLANA, START) == InMaintenance(SERVICE)
    assert station_status(PLANA, END - SECOND) == InMaintenance(SERVICE)


def test_a_station_is_online_again_at_the_end_of_a_window():
    assert station_status(PLANA, END) == Online()


def test_a_station_without_windows_is_always_online():
    assert station_status(load_station_catalogue()[0], START) == Online()


def test_a_span_ending_at_the_window_s_start_does_not_overlap_it():
    assert window_overlapping(PLANA, START - 10 * SECOND, START) is None
    assert window_overlapping(PLANA, START - 10 * SECOND, START + SECOND) == SERVICE


def test_a_span_starting_at_the_window_s_end_does_not_overlap_it():
    assert window_overlapping(PLANA, END, END + 10 * SECOND) is None
    assert window_overlapping(PLANA, END - SECOND, END + 10 * SECOND) == SERVICE


def test_a_span_inside_a_window_or_around_it_overlaps_it():
    assert window_overlapping(PLANA, START + SECOND, END - SECOND) == SERVICE
    assert window_overlapping(PLANA, START - SECOND, END + SECOND) == SERVICE


def test_a_span_over_two_windows_gives_the_earlier_one():
    assert window_overlapping(PLANA, START, LATER.end) == SERVICE
