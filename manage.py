#!/usr/bin/env python3
"""Thrax project CLI: the one entry point for the stack and its tools.

Every command runs in Docker; nothing is installed on the host. Standard library only, so the
host needs nothing but python3 and Docker.

    ./manage.py up [service...]     install from the lockfiles, then start the stack
    ./manage.py down                stop it
    ./manage.py logs [service...]   follow the logs
    ./manage.py sh                  a shell in the toolbox
    ./manage.py run <command...>    run a command in the toolbox, e.g. ./manage.py run pytest
    ./manage.py uv|pnpm|python <args...>
                                    shorthand for run, e.g. ./manage.py uv add httpx
    ./manage.py format              format everything (ruff, oxfmt)
    ./manage.py check               format check, lint, typecheck, import contracts, tests
    ./manage.py test-yamcs          the tests that need the running Yamcs (start it with up)
    ./manage.py test-yamcs-java     the Java tests of Thrax's Yamcs extensions, run by Maven
    ./manage.py password-link <username>
                                    print a link that lets an account choose a new password
    ./manage.py set-roles <username> [operator] [instructor]
                                    give an account exactly these roles; none leaves a Viewer
    ./manage.py hooks               turn on the git hooks in .githooks/ (once per clone)
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COMPOSE = ["docker", "compose", "--profile", "dev"]

# Each step of the full check, in the order a failure is cheapest to find.
CHECK_STEPS = [
    ["ruff", "format", "--check"],
    ["ruff", "check"],
    ["ty", "check"],
    ["lint-imports"],
    ["pytest", "-q", "-n", "auto"],
    ["pnpm", "--filter", "thrax-web", "format:check"],
    ["pnpm", "--filter", "thrax-web", "lint"],
    ["pnpm", "--filter", "thrax-web", "typecheck"],
    ["pnpm", "--filter", "thrax-web", "test"],
]

FORMAT_STEPS = [
    ["ruff", "format"],
    ["ruff", "check", "--fix", "--select", "I"],
    ["pnpm", "--filter", "thrax-web", "format"],
]


def compose(*args: str) -> int:
    """Run docker compose with the dev profile, as the host user."""
    env = {**os.environ, "HOST_UID": str(os.getuid()), "HOST_GID": str(os.getgid())}
    return subprocess.call([*COMPOSE, *args], cwd=ROOT, env=env)


def in_toolbox(*command: str) -> int:
    """Run one command in a fresh toolbox container, with PostgreSQL up for the ops tests."""
    status = compose("up", "--detach", "--wait", "--no-recreate", "postgres")
    return status or compose("run", "--rm", "--no-deps", "toolbox", *command)


def run_steps(steps: list[list[str]]) -> int:
    """Run several commands in one toolbox container, stopping at the first failure."""
    script = " && ".join(" ".join(step) for step in steps)
    return in_toolbox("sh", "-c", script)


def main(argv: list[str]) -> int:
    """Dispatch one manage.py command."""
    command, args = (argv[0], argv[1:]) if argv else ("help", [])
    match command:
        case "up":
            status = compose("up", "-d", "--build", *args)
            return status or compose("ps")
        case "down":
            return compose("down")
        case "logs":
            return compose("logs", "-f", "--tail", "100", *args)
        case "sh":
            return in_toolbox("bash")
        case "run":
            return in_toolbox(*args)
        case "uv" | "pnpm" | "python":
            return in_toolbox(command, *args)
        case "format":
            return run_steps(FORMAT_STEPS)
        case "check":
            return run_steps(CHECK_STEPS)
        case "test-yamcs":
            return compose(
                "run", "--rm", "--no-deps", "yamcs-tests", "pytest", "-m", "yamcs", *args
            )
        case "test-yamcs-java":
            return compose(
                "run",
                "--rm",
                "--no-deps",
                "yamcs",
                "mvn",
                "--batch-mode",
                "--no-transfer-progress",
                "-Dmaven.repo.local=/var/cache/maven",
                "test",
                *args,
            )
        case "password-link":
            return in_toolbox("python", "-m", "thrax.accounts.make_password_link", *args)
        case "set-roles":
            return in_toolbox("python", "-m", "thrax.accounts.set_roles", *args)
        case "hooks":
            return subprocess.call(["git", "config", "core.hooksPath", ".githooks"], cwd=ROOT)
        case _:
            print(__doc__)
            return 0 if command == "help" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
