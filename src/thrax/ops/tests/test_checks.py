"""A Telemetry check passes only on a value received after its step opened, and in range."""

from datetime import UTC, datetime, timedelta

from thrax.ops.checks import read_check, value_text
from thrax.ops.procedures import TelemetryCheck
from thrax.ops.yamcs_client import ReceivedValue

OPENED = datetime(2026, 10, 30, 14, 2, 11, tzinfo=UTC)
AFTER = OPENED + timedelta(seconds=5)
CHARGE = TelemetryCheck(parameter="BAT_SOC", min=30)


def test_no_value_or_one_received_before_the_step_opened_is_waited_past():
    for newest in (None, ReceivedValue(value=96.5, received_at=OPENED)):
        reading = read_check(CHARGE, newest, OPENED)

        assert (reading.value, reading.outcome) == (None, None)


def test_a_fresh_value_in_range_passes_and_one_out_of_range_fails():
    passed = read_check(CHARGE, ReceivedValue(value=30.0, received_at=AFTER), OPENED)
    failed = read_check(CHARGE, ReceivedValue(value=29.99, received_at=AFTER), OPENED)

    assert (passed.value, passed.outcome, passed.received_at) == ("30", "PASS", AFTER)
    assert (failed.value, failed.outcome) == ("29.99", "FAIL")


def test_both_bounds_count():
    check = TelemetryCheck(parameter="BAT_T", min=0, max=45)

    assert read_check(check, ReceivedValue(value=45.1, received_at=AFTER), OPENED).outcome == "FAIL"
    assert read_check(check, ReceivedValue(value=-0.1, received_at=AFTER), OPENED).outcome == "FAIL"
    assert read_check(check, ReceivedValue(value=12, received_at=AFTER), OPENED).outcome == "PASS"


def test_an_enumeration_passes_on_one_of_its_labels():
    check = TelemetryCheck(parameter="OBC_MODE", labels=["NOMINAL"])

    nominal = read_check(check, ReceivedValue(value="NOMINAL", received_at=AFTER), OPENED)
    safe = read_check(check, ReceivedValue(value="SAFE", received_at=AFTER), OPENED)

    assert (nominal.value, nominal.outcome) == ("NOMINAL", "PASS")
    assert (safe.value, safe.outcome) == ("SAFE", "FAIL")


def test_values_are_recorded_without_float_noise():
    assert value_text(96.50000000001) == "96.5"
    assert value_text(30.0) == "30"
    assert value_text(1234) == "1234"
    assert value_text("SAFE") == "SAFE"
