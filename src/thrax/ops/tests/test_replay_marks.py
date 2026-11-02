"""The Operator's marks on an ESA week, and its Reveal: ESA's labels fetched once, and the score."""

from datetime import UTC, date, datetime

from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.replay_truth import Label, TruthUnavailable
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

NOW = datetime(2026, 11, 2, 18, tzinfo=UTC)
WEEK = "2000-03-06"


def label(id_: str, category: str, start: str, end: str, channel: int | None = 1) -> Label:
    return Label.model_validate(
        {"id": id_, "category": category, "channel": channel, "start": start, "end": end}
    )


LABELS = [
    # One anomaly seen on two channels: it counts once.
    label("id_1", "Anomaly", "2000-03-08T13:00:00Z", "2000-03-08T13:30:00Z", channel=2),
    label("id_1", "Anomaly", "2000-03-08T13:05:00Z", "2000-03-08T13:20:00Z", channel=7),
    label("id_2", "Rare Event", "2000-03-11T05:00:00Z", "2000-03-11T10:00:00Z", channel=3),
    label("id_3", "Communication Gap", "2000-03-10T12:00:00Z", "2000-03-10T12:30:00Z", None),
]


class FakeTruth:
    """The replay service's /truth/: the week's labels, counting how often it was asked."""

    def __init__(self, labels: list[Label] | None = None, *, failing: bool = False) -> None:
        self.labels_given = LABELS if labels is None else labels
        self.failing = failing
        self.asked: list[date] = []

    def labels(self, week: date) -> list[Label]:
        self.asked.append(week)
        if self.failing:
            raise TruthUnavailable("The replay service gave no labels (connection refused)")
        return self.labels_given


def ops(database_url: str, truth: FakeTruth | None = None) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            now=lambda: NOW,
            replay_truth=truth or FakeTruth(),
        )
    )


def mark(start: str = "2000-03-08T12:00:00Z", end: str = "2000-03-08T14:00:00Z", **rest) -> dict:
    return {"start": start, "end": end, **rest}


def test_a_mark_is_kept_with_its_interval_channel_and_note(database_url):
    with ops(database_url) as client:
        added = client.post(f"/replay-weeks/{WEEK}/marks", json=mark(channel=12, note="Spike"))
        week = client.get(f"/replay-weeks/{WEEK}").json()

    assert added.status_code == 201
    assert week == {
        "week_start": WEEK,
        "revealed": None,
        "marks": [
            {
                "id": added.json()["id"],
                "start": "2000-03-08T12:00:00Z",
                "end": "2000-03-08T14:00:00Z",
                "channel": 12,
                "note": "Spike",
                "created_at": "2026-11-02T18:00:00Z",
                "edited_at": None,
                "hit": None,
            }
        ],
    }


def test_a_mark_with_no_channel_is_on_any_channel(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark())
        [kept] = client.get(f"/replay-weeks/{WEEK}").json()["marks"]

    assert (kept["channel"], kept["note"]) == (None, "")


def test_marks_can_be_edited_and_removed(database_url):
    with ops(database_url) as client:
        first = client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).json()
        second = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-10T00:00:00Z", "2000-03-10T01:00:00Z")
        ).json()

        edited = client.put(
            f"/replay-weeks/{WEEK}/marks/{first['id']}", json=mark(channel=3, note="Drift")
        )
        removed = client.delete(f"/replay-weeks/{WEEK}/marks/{second['id']}")
        marks = client.get(f"/replay-weeks/{WEEK}").json()["marks"]

    assert (edited.status_code, removed.status_code) == (200, 204)
    assert [(each["id"], each["channel"], each["note"], each["edited_at"]) for each in marks] == [
        (first["id"], 3, "Drift", "2026-11-02T18:00:00Z")
    ]


def test_a_mark_must_lie_inside_its_week_and_have_a_length(database_url):
    with ops(database_url) as client:
        before = client.post(f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-05T23:00:00Z"))
        after = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-12T23:00:00Z", "2000-03-13T00:00:01Z")
        )
        backwards = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-08T14:00:00Z", "2000-03-08T12:00:00Z")
        )
        not_a_monday = client.post("/replay-weeks/2000-03-07/marks", json=mark())
        no_channel_101 = client.post(f"/replay-weeks/{WEEK}/marks", json=mark(channel=101))

    assert [
        each.status_code for each in (before, after, backwards, not_a_monday, no_channel_101)
    ] == [422, 422, 422, 422, 422]


def test_a_missing_mark_is_a_404(database_url):
    with ops(database_url) as client:
        assert client.put(f"/replay-weeks/{WEEK}/marks/999", json=mark()).status_code == 404
        assert client.delete(f"/replay-weeks/{WEEK}/marks/999").status_code == 404


def test_a_revealed_weeks_marks_cant_change(database_url):
    with ops(database_url) as client:
        kept = client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).json()
        assert client.post(f"/replay-weeks/{WEEK}/reveal").status_code == 200

        assert client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).status_code == 409
        assert (
            client.put(f"/replay-weeks/{WEEK}/marks/{kept['id']}", json=mark()).status_code == 409
        )
        assert client.delete(f"/replay-weeks/{WEEK}/marks/{kept['id']}").status_code == 409


def test_the_weeks_list_counts_each_weeks_marks(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark())
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark(note="Again"))
        client.post(
            "/replay-weeks/2000-01-03/marks",
            json=mark("2000-01-04T00:00:00Z", "2000-01-04T01:00:00Z"),
        )

        weeks = client.get("/replay-weeks").json()

    assert [(each["week_start"], each["marks"], each["score"]) for each in weeks] == [
        ("2000-01-03", 1, None),
        (WEEK, 2, None),
    ]


def test_marks_belong_to_no_mission_and_never_reach_the_logbook(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark(note="Spike"))
        logbook = client.get("/logbook", params={"day": "2026-11-02"}).json()

    assert all("Spike" not in str(entry) for entry in logbook)


def marked(client: TestClient) -> None:
    """Three marks: one on the anomaly by another channel, one on the gap alone, one on nothing."""
    client.post(f"/replay-weeks/{WEEK}/marks", json=mark(channel=40, note="Odd"))
    client.post(
        f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-10T12:10:00Z", "2000-03-10T12:20:00Z")
    )
    client.post(
        f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-07T00:00:00Z", "2000-03-07T01:00:00Z")
    )


def test_reveal_scores_marks_by_time_and_counts_an_anomaly_once(database_url):
    with ops(database_url) as client:
        marked(client)

        revealed = client.post(f"/replay-weeks/{WEEK}/reveal").json()

    assert revealed["revealed"]["score"] == {"found": 1, "of": 2, "false_marks": 2}
    assert [(each["id"], each["found"]) for each in revealed["revealed"]["labels"]] == [
        ("id_1", True),
        ("id_1", True),
        ("id_2", False),
        ("id_3", None),
    ]
    # Marks come back in time order: nothing, the anomaly, the gap.
    assert [each["hit"] for each in revealed["marks"]] == [False, True, False]


def test_reveal_asks_for_the_labels_once_and_cant_be_undone(database_url):
    truth = FakeTruth()
    with ops(database_url, truth) as client:
        marked(client)
        first = client.post(f"/replay-weeks/{WEEK}/reveal")
        second = client.post(f"/replay-weeks/{WEEK}/reveal")

    assert (first.status_code, second.status_code) == (200, 409)
    assert truth.asked == [date(2000, 3, 6)]


def test_a_revealed_week_stays_revealed_without_the_replay_service(database_url):
    with ops(database_url) as client:
        marked(client)
        client.post(f"/replay-weeks/{WEEK}/reveal")

    with ops(database_url, FakeTruth(failing=True)) as client:
        week = client.get(f"/replay-weeks/{WEEK}").json()
        weeks = client.get("/replay-weeks").json()

    assert week["revealed"]["score"] == {"found": 1, "of": 2, "false_marks": 2}
    assert week["revealed"]["revealed_at"] == "2026-11-02T18:00:00Z"
    assert [each["score"] for each in weeks] == [{"found": 1, "of": 2, "false_marks": 2}]


def test_before_reveal_no_answer_holds_a_label(database_url):
    truth = FakeTruth()
    with ops(database_url, truth) as client:
        marked(client)
        answers = [
            client.get(f"/replay-weeks/{WEEK}").text,
            client.get("/replay-weeks").text,
        ]

    assert truth.asked == []
    for answer in answers:
        assert "id_1" not in answer and "Rare Event" not in answer


def test_a_reveal_the_replay_service_cant_answer_reveals_nothing(database_url):
    with ops(database_url, FakeTruth(failing=True)) as client:
        kept = client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).json()

        refused = client.post(f"/replay-weeks/{WEEK}/reveal")
        week = client.get(f"/replay-weeks/{WEEK}").json()
        still_editable = client.put(f"/replay-weeks/{WEEK}/marks/{kept['id']}", json=mark(note="x"))

    assert refused.status_code == 503
    assert week["revealed"] is None
    assert still_editable.status_code == 200


def test_a_week_revealed_with_no_marks_found_nothing(database_url):
    with ops(database_url) as client:
        revealed = client.post(f"/replay-weeks/{WEEK}/reveal").json()

    assert revealed["revealed"]["score"] == {"found": 0, "of": 2, "false_marks": 0}
