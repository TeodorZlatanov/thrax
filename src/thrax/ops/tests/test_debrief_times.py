"""The debrief's measured times: to detect, to diagnose and to recover, from each Fault's onset."""

from datetime import UTC, datetime, timedelta

from thrax.ops.debrief_times import (
    AlarmSeen,
    AnomalySeen,
    LinkSeen,
    Sample,
    Times,
    measure,
)
from thrax.ops.procedures import TelemetryCheck

ONSET = datetime(2026, 10, 30, 2, 0, tzinfo=UTC)
END = ONSET + timedelta(hours=8)
BAT_T = TelemetryCheck(parameter="BAT_T", min=0)


def at(minutes: float) -> datetime:
    return ONSET + timedelta(minutes=minutes)


def alarm(raised: float, acknowledged: float | None) -> AlarmSeen:
    return AlarmSeen(
        name="/BALKAN2/BAT_T",
        triggered_at=at(raised),
        acknowledged_at=None if acknowledged is None else at(acknowledged),
    )


def times(**records) -> Times:
    return measure(
        onset=records.get("onset", ONSET),
        check=records.get("check", BAT_T),
        alarms=records.get("alarms", []),
        anomalies=records.get("anomalies", []),
        entries=records.get("entries", {}),
        samples=records.get("samples", []),
        end=END,
    )


def test_detection_is_the_first_acknowledgement_of_an_alarm_raised_after_the_onset():
    measured = times(alarms=[alarm(-5, 1), alarm(10, 42), alarm(20, 30)])

    assert measured.detect_s == 30 * 60


def test_an_unacknowledged_alarm_doesnt_detect_but_an_anomaly_opened_after_the_onset_does():
    anomaly = AnomalySeen(opened_at=at(55), links=[])
    measured = times(alarms=[alarm(10, None)], anomalies=[anomaly])

    assert measured.detect_s == 55 * 60


def test_detection_is_the_earlier_of_an_acknowledgement_and_an_anomaly():
    anomaly = AnomalySeen(opened_at=at(25), links=[])

    assert times(alarms=[alarm(10, 42)], anomalies=[anomaly]).detect_s == 25 * 60
    early = AnomalySeen(opened_at=at(-3), links=[])
    assert times(alarms=[alarm(10, 42)], anomalies=[early]).detect_s == 42 * 60


def test_diagnosis_is_the_first_link_to_an_alarm_or_entry_from_after_the_onset():
    raised = at(10).isoformat().replace("+00:00", "Z")
    before = at(-10).isoformat().replace("+00:00", "Z")
    anomaly = AnomalySeen(
        opened_at=at(30),
        links=[
            LinkSeen(kind="alarm", target=f"/BALKAN2/BAT_T@{before}", added_at=at(31)),
            LinkSeen(kind="entry", target="2026-10-30/7", added_at=at(50)),
            LinkSeen(kind="alarm", target=f"/BALKAN2/BAT_T@{raised}", added_at=at(64)),
            LinkSeen(kind="run", target="3", added_at=at(40)),
        ],
    )

    measured = times(anomalies=[anomaly], entries={"2026-10-30/7": at(12)})

    assert measured.diagnose_s == 50 * 60


def test_an_entry_from_before_the_onset_doesnt_diagnose():
    anomaly = AnomalySeen(
        opened_at=at(30), links=[LinkSeen(kind="entry", target="2026-10-30/2", added_at=at(30))]
    )

    assert times(anomalies=[anomaly], entries={"2026-10-30/2": at(-1)}).diagnose_s is None


def test_recovery_is_the_first_sample_after_the_onset_that_passes_live_or_dumped():
    samples = [
        Sample(at=at(-60), value="5.0"),
        Sample(at=at(10), value="-1.5"),
        # Dumped later, but generated here: it counts at its own time.
        Sample(at=at(130), value="0.2"),
        Sample(at=at(200), value="3.0"),
    ]

    assert times(samples=samples).recover_s == 130 * 60


def test_labels_check_and_no_check():
    nominal = TelemetryCheck(parameter="OBC_MODE", labels=["NOMINAL"])
    samples = [Sample(at=at(1), value="SAFE"), Sample(at=at(9), value="NOMINAL")]

    assert times(check=nominal, samples=samples).recover_s == 9 * 60
    assert times(check=None, samples=samples).recover_s is None


def test_nothing_reached_is_none_and_nothing_after_the_end_counts():
    late = AnomalySeen(opened_at=END + timedelta(minutes=1), links=[])

    assert times(anomalies=[late]) == Times(detect_s=None, diagnose_s=None, recover_s=None)


def test_two_overlapping_faults_each_count_the_same_evidence_from_their_own_onset():
    evidence = {"alarms": [alarm(40, 45)]}

    first = times(**evidence)
    second = times(onset=at(30), **evidence)

    assert (first.detect_s, second.detect_s) == (45 * 60, 15 * 60)
