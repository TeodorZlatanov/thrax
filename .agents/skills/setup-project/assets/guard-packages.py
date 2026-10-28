#!/usr/bin/env python3
"""Package-age guard: no package version younger than five days gets installed.

The package managers enforce the minimum themselves, through project config that applies to every
agent and every person: pnpm `minimumReleaseAge`, npm `min-release-age`, uv `exclude-newer`. When the
newest version is too young they resolve to the newest one that is old enough. This script is the
backstop around them.

As a Claude Code PreToolUse hook (matcher: Bash), reading the hook JSON on stdin:
  - denies adding or upgrading packages when the project's config for that package manager is
    missing or below five days, and says how to fix it;
  - when local dev runs in Docker (the **Toolbox:** line in docs/agents/commands.md names a command
    prefix such as `./dev.sh` or `./manage.py toolbox`, or a `dev.sh` exists at the repo root),
    denies installing on the host and points to the toolbox instead;
  - asks before commands that download and run the newest version of a package (npx, dlx,
    create, uvx), which the config may not cover;
  - asks before pip, which can't hold versions back.

  guard-packages.py --check    report each package manager in the repo, exit 1 if one lacks the minimum
"""
import json
import os
import re
import shlex
import subprocess
import sys

MIN_DAYS = 5
WRAPPERS = {"sudo", "command", "exec", "time", "nice", "env"}
# rtk runs the command after it (`rtk pnpm add x`, `rtk err ./dev.sh pnpm add x`),
# so the guard looks through it the way it looks through sudo.
RTK_RUNNERS = {"err", "test", "summary", "run", "bypass", "proxy"}
CONTAINER_RUNNERS = {"docker", "podman"}


def repo_root():
    root = os.environ.get("CLAUDE_PROJECT_DIR")
    if root:
        return root
    try:
        return subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return os.getcwd()


def read(root, name):
    try:
        with open(os.path.join(root, name), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def days_in(value):
    """Days in a uv duration ("5 days", "1 week", "P7D", "120 hours"), or None for a fixed date."""
    v = value.strip().strip("\"'").lower()
    m = re.fullmatch(r"p(\d+)d", v)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"pt(\d+)h", v)
    if m:
        return int(m.group(1)) / 24
    m = re.fullmatch(r"(\d+)\s*(day|days|week|weeks|hour|hours)", v)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return n * 7 if unit.startswith("week") else n / 24 if unit.startswith("hour") else n
    return None


# Each check returns None when the minimum is in place, or the fix to apply.
def npm_fix(root):
    m = re.search(r"^\s*min-release-age\s*=\s*(\d+)", read(root, ".npmrc"), re.M)
    if m and int(m.group(1)) >= MIN_DAYS:
        return None
    return f"add `min-release-age={MIN_DAYS}` (days, npm 11.10 or later) to .npmrc at the repo root"


def pnpm_fix(root):
    m = re.search(r"^\s*minimumReleaseAge\s*:\s*(\d+)", read(root, "pnpm-workspace.yaml"), re.M)
    if m and int(m.group(1)) >= MIN_DAYS * 1440:
        return None
    return f"add `minimumReleaseAge: {MIN_DAYS * 1440}` (minutes, pnpm 10.16 or later) to pnpm-workspace.yaml at the repo root"


def uv_fix(root):
    text = read(root, "pyproject.toml") + "\n" + read(root, "uv.toml")
    m = re.search(r"^\s*exclude-newer\s*=\s*(.+)$", text, re.M)
    if m:
        d = days_in(m.group(1))
        if d is None or d >= MIN_DAYS:
            return None
    return f'add `exclude-newer = "{MIN_DAYS} days"` under [tool.uv] in pyproject.toml'


def yarn_fix(root):
    if re.search(r"^\s*npmMinimalAgeGate\s*:", read(root, ".yarnrc.yml"), re.M):
        return None
    return f"set Yarn's minimum package age (`npmMinimalAgeGate` in .yarnrc.yml, Yarn 4.10 or later) to {MIN_DAYS} days"


def bun_fix(root):
    m = re.search(r"^\s*minimumReleaseAge\s*=\s*(\d+)", read(root, "bunfig.toml"), re.M)
    if m and int(m.group(1)) >= MIN_DAYS * 86400:
        return None
    return f"add `minimumReleaseAge = {MIN_DAYS * 86400}` (seconds) under [install] in bunfig.toml"


FIXES = {"npm": npm_fix, "pnpm": pnpm_fix, "uv": uv_fix, "yarn": yarn_fix, "bun": bun_fix}
LOCKFILES = {"npm": "package-lock.json", "pnpm": "pnpm-lock.yaml", "uv": "uv.lock", "yarn": "yarn.lock", "bun": "bun.lock"}


def positional(args):
    return [a for a in args if not a.startswith("-")]


def classify(tool, args):
    """("install", manager), ("runs-latest", None), ("pip", None), ("no-gate", tool), or None."""
    pos = positional(args)
    sub = pos[0] if pos else ""
    rest = pos[1:]
    if tool == "npx" or tool == "bunx" or tool == "uvx" or tool == "pipx":
        return ("runs-latest", None)
    if tool == "npm":
        if sub in {"install", "i", "in", "add", "isntall"} and rest:
            return ("install", "npm")
        if sub in {"update", "up", "upgrade"}:
            return ("install", "npm")
        if sub in {"exec", "x", "create", "init"} and rest:
            return ("runs-latest", None)
    if tool in {"pnpm", "yarn"}:
        if sub in {"add", "update", "up", "upgrade"} or (sub in {"install", "i"} and rest):
            return ("install", tool)
        if sub in {"dlx", "create"}:
            return ("runs-latest", None)
    if tool == "bun":
        if sub in {"add", "update"} or (sub in {"install", "i"} and rest):
            return ("install", "bun")
        if sub == "x":
            return ("runs-latest", None)
    if tool == "uv":
        if sub == "add":
            return ("install", "uv")
        if sub in {"lock", "sync"} and any(a in {"--upgrade", "-U"} or a.startswith("--upgrade-package") or a == "-P" for a in args):
            return ("install", "uv")
        if sub == "pip" and rest[:1] == ["install"]:
            return ("install", "uv")
        if sub == "tool" and rest[:1] in (["run"], ["install"]):
            return ("runs-latest", None)
    if tool in {"pip", "pip3"} and sub == "install":
        return ("pip", None)
    if tool == "poetry" and sub in {"add", "update"}:
        return ("no-gate", "poetry")
    return None


def toolbox(root):
    """The command prefix that runs package commands in a container, as a word list, or None."""
    m = re.search(r"^\*\*Toolbox:\*\*\s*`([^`]+)`", read(root, "docs/agents/commands.md"), re.M)
    if m and m.group(1).strip().lower() not in {"none", ""} and not m.group(1).startswith("<"):
        return shlex.split(m.group(1))
    if os.path.exists(os.path.join(root, "dev.sh")):
        return ["./dev.sh"]
    return None


def same_command(a, b):
    return os.path.basename(a) == os.path.basename(b)


def commands(cmd, prefix):
    for seg in re.split(r"&&|\|\||;|\||\n|\$\(|`", cmd):
        try:
            words = shlex.split(seg)
        except ValueError:
            words = seg.split()
        while words and (re.fullmatch(r"\w+=.*", words[0]) or words[0] in WRAPPERS
                         or os.path.basename(words[0]) == "rtk"):
            if os.path.basename(words[0]) == "rtk" and words[1:2] and words[1] in RTK_RUNNERS:
                words = words[1:]
            words = words[1:]
        if not words:
            continue
        tool = os.path.basename(words[0])
        if tool in CONTAINER_RUNNERS:
            continue  # runs inside a container, where the same project config applies
        in_container = tool == "dev.sh" or bool(
            prefix and len(words) >= len(prefix) and all(same_command(w, p) for w, p in zip(words, prefix)))
        if in_container:  # <toolbox> [run] <tool> <args>: runs in the container
            words = words[len(prefix) if prefix and tool != "dev.sh" else 1:]
            if words[:1] == ["run"]:
                words = words[1:]
            if not words:
                continue
            tool = os.path.basename(words[0])
        args = words[1:]
        if re.fullmatch(r"python[\d.]*", tool) and args[:2] == ["-m", "pip"]:
            tool, args = "pip", args[2:]
        yield tool, args, in_container


def decide(decision, reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}}))
    sys.exit(0)


def hook():
    try:
        cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except Exception:
        return
    root = repo_root()
    prefix = toolbox(root)
    in_docker = prefix is not None
    run_hint = " ".join(prefix) if prefix else "./dev.sh"
    ask = None
    for tool, args, in_container in commands(cmd, prefix):
        kind = classify(tool, args)
        if not kind:
            continue
        what, manager = kind
        if in_container and what != "runs-latest":
            continue  # the toolbox applies the project's config itself
        if in_docker and what in {"install", "pip", "no-gate"}:
            decide("deny", f"Local dev runs in Docker in this project: run package commands in the toolbox instead of on the host, e.g. `{run_hint} {tool} {' '.join(args)}`.")
        if what == "install":
            fix = FIXES[manager](root)
            if fix:
                decide("deny", f"Packages must be at least {MIN_DAYS} days old (supply-chain protection), and this project's {manager} config doesn't enforce it yet. First {fix}; then {manager} installs the newest version that is old enough.")
        elif what == "no-gate":
            decide("deny", f"{manager} can't hold back versions newer than {MIN_DAYS} days. Use uv instead (`uv add`, with `exclude-newer = \"{MIN_DAYS} days\"` in pyproject.toml), or ask the user.")
        elif what == "pip":
            ask = ask or f"pip can't hold back versions newer than {MIN_DAYS} days. Prefer uv (`uv add` / `uv pip install`, with exclude-newer set); confirm only if every version here is pinned and known to be older than {MIN_DAYS} days."
        elif what == "runs-latest":
            ask = ask or f"This downloads and runs the newest version of a package, which may be younger than {MIN_DAYS} days. Pin a version at least {MIN_DAYS} days old (e.g. `npx create-vite@<version>`), or confirm."
    if ask:
        decide("ask", ask)


def check():
    root = repo_root()
    found = [m for m, lock in LOCKFILES.items() if os.path.exists(os.path.join(root, lock))]
    if os.path.exists(os.path.join(root, "pyproject.toml")) and "uv" not in found:
        found.append("uv")
    if os.path.exists(os.path.join(root, "package.json")) and not set(found) & {"npm", "pnpm", "yarn", "bun"}:
        found.append("pnpm" if os.path.exists(os.path.join(root, "pnpm-workspace.yaml")) else "npm")
    if not found:
        print("No package manager found yet.")
        return 0
    bad = 0
    for m in found:
        fix = FIXES[m](root)
        print(f"{m}: " + ("ok" if not fix else f"missing: {fix}"))
        bad += bool(fix)
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        sys.exit(check())
    hook()
