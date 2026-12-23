"""The rules: what each role may do, and that nothing gets past them by being written oddly."""

import pytest

from thrax.accounts.rules import Role, refusal

VIEWER, OPERATOR, INSTRUCTOR = Role.VIEWER, Role.OPERATOR, Role.INSTRUCTOR


def allowed(method: str, uri: str) -> set[Role]:
    return {role for role in Role if refusal(role, method, uri) is None}


@pytest.mark.parametrize(
    ("method", "uri", "roles"),
    [
        ("GET", "/api/ops/logbook?limit=20&mission=fleet", {VIEWER, OPERATOR, INSTRUCTOR}),
        ("GET", "/api/sim/69024/clock", {VIEWER, OPERATOR, INSTRUCTOR}),
        ("GET", "/yamcs/api/websocket", {VIEWER, OPERATOR, INSTRUCTOR}),
        # Yamcs's own pages list these by POST.
        ("POST", "/yamcs/api/archive/thrax/events:list", {VIEWER, OPERATOR, INSTRUCTOR}),
        ("POST", "/yamcs/api/archive/thrax/packets:list?fields=id", {VIEWER, OPERATOR, INSTRUCTOR}),
        ("POST", "/yamcs/api/archive/thrax:streamPacketIndex", {VIEWER, OPERATOR, INSTRUCTOR}),
        ("POST", "/api/ops/commands?mission=live-62611", {OPERATOR}),
        ("DELETE", "/api/ops/commands/1798-op-3", {OPERATOR}),
        ("POST", "/api/stations/conflicts/plana%3A2026-12-23T10%3A00Z/choice", {OPERATOR}),
        ("POST", "/api/ops/debriefs/53/sign", {OPERATOR}),
        ("POST", "/api/ops/scenario-runs", {INSTRUCTOR}),
        ("PUT", "/api/ops/scenario-runs/active/clock", {INSTRUCTOR}),
        ("GET", "/api/ops/scenarios", {INSTRUCTOR}),
        ("HEAD", "/api/ops/scenarios", {INSTRUCTOR}),
        ("GET", "/api/ops/scenario-runs/active/faults", {INSTRUCTOR}),
        ("GET", "/api/ops/scenario-runs/active", {VIEWER, OPERATOR, INSTRUCTOR}),
    ],
)
def test_each_role_may_do_its_own_work(method, uri, roles):
    assert allowed(method, uri) == roles


@pytest.mark.parametrize(
    ("method", "uri"),
    [
        # Yamcs is only read from a browser.
        ("POST", "/yamcs/api/processors/thrax/realtime/commands/BALKAN2/PING"),
        ("POST", "/yamcs/api/processors/thrax/realtime/queues/next-pass/commands/1:accept"),
        ("PATCH", "/yamcs/api/links/thrax/udp-in"),
        ("POST", "/yamcs/api/archive/thrax:executeSql"),
        ("POST", "/yamcs/api/archive/thrax/events"),
        ("POST", "/yamcs/api/archive/x/../y/events:list"),
        ("POST", "/yamcs/api/processors/thrax/realtime/parameters:batchSet"),
        # Between services only.
        ("POST", "/api/stations/choices/plan"),
        ("POST", "/api/scenario/sim/instructor/faults"),
        # What no service has, or none has a rule for.
        ("DELETE", "/api/ops/logbook/notes"),
        ("POST", "/api/ops/anything/new"),
        ("BREW", "/api/ops/commands"),
    ],
)
def test_what_has_no_rule_nobody_may_do(method, uri):
    assert allowed(method, uri) == set()


@pytest.mark.parametrize(
    "uri",
    [
        "/api/ops//scenarios",
        "/api/ops/./scenarios",
        "/api/ops/x/../scenarios",
        "/api/ops/%2e%2e/ops/scenarios",
        "/api/ops%2Fscenarios",
        "/api/ops/x%2F..%2Fscenarios",
        "/api/ops/%2573cenarios",
        "/API/ops/scenarios",
        "/api/OPS/scenarios",
        "/api//ops/scenarios",
        "//api/ops/scenarios",
        "/yamcs/../api/ops/scenarios",
        "/yamcs/..%2Fapi/ops/scenarios",
        "/yamcs/%2e%2e/api/ops/scenarios",
        "/yamcs\\..\\api\\ops\\scenarios",
        "/YAMCS/api",
        "/api",
        "/api/nothing",
        "",
    ],
)
def test_an_address_written_oddly_is_refused_to_everyone(uri):
    assert allowed("GET", uri) == set()


def test_a_plain_address_is_the_same_with_its_letters_encoded_or_a_slash_after_it():
    assert allowed("GET", "/api/ops/%73cenarios") == {INSTRUCTOR}
    assert allowed("GET", "/api/ops/scenarios/") == {INSTRUCTOR}


def test_a_refusal_says_which_role_is_needed():
    refused = refusal(INSTRUCTOR, "POST", "/api/ops/logbook/notes")

    assert refused is not None
    assert (refused.problem, refused.needs) == ("Only an Operator can do this.", OPERATOR)
