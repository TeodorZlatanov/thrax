# Commands

The exact commands for working in this repo. Skills read this instead of guessing: `build-task` and `test-first` for typecheck and single test runs, `code-review` and `lessons-learned` for the check that should already exist, `debug` for a fast loop.

**Toolbox:** `<the command prefix that runs package commands in a container, e.g. ./dev.sh or ./manage.py toolbox; or none>`

When the toolbox isn't `none`, every command below runs through it, and installing on the host is refused.

| Job | Command | Notes |
|---|---|---|
| Install dependencies | `<command>` | |
| Run the app locally | `<command>` | <URL it serves, where its logs go> |
| Lint | `<command>` | |
| Format | `<command>` | |
| Typecheck | `<command>` | |
| Test, everything | `<command>` | <roughly how long it takes> |
| Test, one file | `<command> <path>` | |
| Build | `<command>` | |
| Full check (what CI and the pre-commit hook run) | `<command>` | |
| Check the CI workflows (actionlint, zizmor) | `<command, or none without CI>` | Before pushing a change to `.github/` |
| Production images: build, then lint, test, scan | `.docker/prod/images.sh build`, `... lint`, `... test`, `... scan` | <or none> |
| Deploy, and roll back | `<command, or none>` | <environment, who approves> |

Write `none` in a row that has no command, rather than deleting it: a missing typecheck or test command is a gap `lessons-learned` should see.

## Gotchas

<Anything a newcomer gets wrong: a command that must run inside a container, a code generator to re-run after editing a schema, a service that must be up first. Delete this section if there is nothing.>
