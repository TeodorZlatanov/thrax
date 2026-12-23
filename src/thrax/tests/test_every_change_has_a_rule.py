"""Every change a service can make is either given to a role, or kept from browsers on purpose.

A new endpoint fails here until it has a rule in `accounts/rules.py`. It stands outside the
services, because it reads all of them.
"""

import re
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.routing import Route

from thrax.accounts.rules import CHANGES, READING, Role, refusal
from thrax.fleet.registry import first_fleet
from thrax.flight_dynamics.app import app as flight_dynamics
from thrax.ops.app import app as ops
from thrax.replay.app import app as replay
from thrax.sim.app import app as sim
from thrax.sim.scenario_app import app as scenario_sim
from thrax.stations.app import app as stations

SERVICES: dict[str, FastAPI] = {
    "/api/fd": flight_dynamics,
    "/api/ops": ops,
    "/api/replay": replay,
    "/api/sim": sim,
    "/api/stations": stations,
    "/api/scenario/sim": scenario_sim,
}

BETWEEN_SERVICES = {
    # ops hands the stations an approved Pass plan.
    "POST /api/stations/choices/plan",
}
"""The changes no browser may ask for. A Scenario service's `/instructor/` ones are never routed."""


def _changes(prefix: str, service: FastAPI) -> set[str]:
    """Every change `service` can be asked for through the proxy, as the rules write it."""
    found = set()
    for route in service.routes:
        # Fail on what this can't read, such as a mounted app, whose changes would go unseen.
        assert isinstance(route, Route | APIRoute), route
        for method in (route.methods or set()) - READING:
            path = re.sub(r"{[^}]+}", "{}", route.path)
            if not path.startswith("/instructor/"):
                found.add(f"{method} {prefix}{path}")
    return found


@pytest.fixture(scope="module")
def actions(tmp_path_factory) -> set[str]:
    """Every change of every service, those of the apps it hosts for each spacecraft included."""
    found = set().union(*(_changes(*each) for each in SERVICES.items()))
    with pytest.MonkeyPatch.context() as patch:
        state = tmp_path_factory.mktemp("state")
        patch.setenv("THRAX_SIM_STATE", str(state))
        patch.setattr("thrax.stations.app.STATE", state)
        spacecraft = first_fleet(datetime.now(UTC))[0]
        for prefix, service in SERVICES.items():
            if hasattr(service.state, "build"):
                found |= _changes(f"{prefix}/{{}}", service.state.build(spacecraft))
    return found


def _roles(action: str) -> set[Role]:
    method, address = action.split(maxsplit=1)
    return {role for role in Role if refusal(role, method, address.replace("{}", "1")) is None}


def test_each_change_is_given_to_one_role_or_kept_between_services(actions):
    unruled = {
        action
        for action in actions
        if len(_roles(action)) != (0 if action in BETWEEN_SERVICES else 1)
    }

    assert unruled == set(), "Give each a role in accounts/rules.py, or list it above"


def test_every_rule_is_about_a_change_that_exists(actions):
    assert {f"{rule.method} {rule.address}" for rule in CHANGES} == actions - BETWEEN_SERVICES


def test_the_report_of_who_may_do_what():
    """`./manage.py run pytest -s -k who_may_do_what` prints it, to be read through."""
    print()
    for role in (Role.OPERATOR, Role.INSTRUCTOR):
        print(f"Only an {role.capitalize()}:")
        for rule in CHANGES:
            if rule.role is role:
                print(f"  {rule.method:6} {rule.address}")
    print("Nobody from a browser:")
    for action in sorted(BETWEEN_SERVICES):
        print(f"  {action}")
    print("  every change in Yamcs, and every /instructor/ address")
