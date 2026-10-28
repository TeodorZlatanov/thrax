---
name: skill-guide
description: Ask which skill or flow fits your situation. A router over the skills agent-kit installs.
disable-model-invocation: true
---

# Skill Guide

You don't remember every skill, so ask.

Before stating what a skill does or recommending a step be skipped, read that skill's `SKILL.md`: the summaries here are for orientation only.

A **flow** is a path through the skills. Most work travels one **main flow**; a few **on-ramps** merge onto it. Everything else is standalone, or a vocabulary layer underneath.

## Precondition

**`/setup-project`**, once per repo: it writes the config every other skill reads (instruction files, issue tracker, conventions, Docker, commands, blueprint settings, browsers, guardrails, CI and releases), adopting what the project already has. Re-run it only to check or change that config.

- **A new project** (`new-project.sh`, which already put in the safety rails): `/explore-idea`, `/write-blueprint`, sign-off, **then** `/setup-project`, which creates the app skeleton from the signed-off `tech.md` and sets everything up against real commands.
- **An existing project** (`install.sh`): `/setup-project` first. The first feature's `/write-blueprint` then writes a baseline of the product as it exists before planning the change.

## The main flow: idea → signed-off plan → ship

1. **`/explore-idea`** sharpens the idea by interview, keeping what it learns in `GLOSSARY.md` and ADRs.
2. **Branch: can every question be settled in conversation?** If one needs a runnable answer (state, business logic, a UI you have to see), detour: **`/handoff`** out, **`/prototype`** in a fresh session, **`/handoff`** back what you learned.
3. **Branch: does the work change what is being built?** A new product, or a feature that adds or changes features, screens, stored data, roles, or integrations:
   - **`/write-blueprint`** drafts or updates the six pre-build documents in `docs/blueprint/` (in an existing codebase, the first time, it writes a baseline of the product as it exists before the feature) (product requirements, technical requirements, app flow, design brief, data and access, build plan), in plain language a client can sign off.
   - A human reads them and **signs off**. **`check-blueprint`** runs the six-box check: 6 of 6 and building can start; 3 to 5, write the missing ones first; 0 to 2, stop. Data and access is the box never to skip.
   - Bug fixes and changes that touch none of the six skip this step.
4. **Branch: is this a multi-session build?**
   - **Yes** → **`/write-spec`** turns the thread (and, for blueprinted work, the current stage of `plan.md` with the blueprint IDs it covers) into a spec, then **`/create-tasks`** splits it into tracer-bullet tasks with **blocking edges**. Work them with **`/build-task`** per task, clearing context between tasks, or **`/build-spec`** for the whole spec at once on one integration branch, with implementer subagents running across the ready frontier.
   - **No** → **`/build-task`** right here.

   Either way the code is built by driving **`/test-first`** at agreed seams and closes out with **`/code-review`** (Standards and Spec as parallel sub-agents, plus Interface when the design pack is installed and the diff touches UI).
5. **Stage sign-off.** For blueprinted work, when a stage's tasks are done, the human runs that stage's sign-off check from `plan.md` before the next stage starts (`ui-screenshots` prepares the captures and scorecard for it).
6. **`/lessons-learned`** closes the loop: it suggests changes to the agent's **environment** (navigation pointers, automated checks, coding standards, steering files, tooling), so the next build starts from a better one.

### Context hygiene

Keep exploring the idea, the blueprint, the spec, and the tasks in one context window when they fit, so each builds on the same thinking. Sign-off is a natural place to clear: the signed-off documents are now the primary source. The limit is the **smart zone** (about 150k tokens, past which the model's attention degrades): approaching it, `/compact` at the nearest phase boundary rather than pushing on degraded. Run `/lessons-learned` before clearing the session it looks back on. Measure rather than guess: `/context` shows what fills the window, and `npx ccusage@20.0.34 daily` what the sessions cost.

## Commits, pull requests, and issues

All three follow `docs/agents/git-conventions.md`, and the code follows the rules in `.agents/rules/`.

- **`commit`**: one logical change per commit, `type(scope): summary` with a body that says why. `/build-task` uses it; the commit-msg hook enforces the format.
- **`/open-pr`**: opens or updates the branch's pull request, title `[TYPE] Area: summary`, a plain-language "What this does" first, written from every commit on the branch.
- **`create-issue`**: files a bug, feature, security hardening, performance, tech debt, or docs issue in the template's shape, after checking the code so it points at real files. Planned work goes through `/create-tasks` instead.

## Shipping

- **`ci-pipeline`**: CI runs the same check as the pre-commit hook on every pull request, plus a secrets scan and a workflow lint; **All checks passed** is the one required check. The agent reaches for it when a run goes red (it reads the failed log, reproduces locally, and fixes the cause) and when a workflow changes.
- **`container-images`**: production Dockerfiles (two stages, pinned bases, non-root) and their checks (hadolint, structure tests, Trivy).
- **`/release`**: cuts a version once main is green: the next version from the commits, release notes written from the code, the tag on your yes, then it watches the release workflow and publishes the notes.

## On-ramps

- **Something's broken** → **`debug`**, for the bug that resists a first glance. It builds a **tight** feedback loop that goes red on this bug before theorising, then fixes it with a regression test. Follow with `/lessons-learned`; where there's no seam to lock the bug down, that's a job for `/find-refactors`.

## Codebase health

- **`/find-refactors`** surveys the codebase for **deepening opportunities**, every few days. Picking one generates an idea for `/explore-idea`.

## Vocabulary underneath

Model-invoked references other skills pull in. Reach for them directly when the words, not the process, are the problem.

- **`glossary-and-decisions`**: sharpen the project's domain language in `GLOSSARY.md`, and record hard-to-reverse decisions as ADRs.
- **`module-design`**: the deep-module vocabulary (module, interface, depth, seam, adapter, leverage, locality).

## Phase boundaries

At the boundary between two phases there are five moves: **continue**, **`/clear`**, **`/handoff`** (only for a new harness, directory, or colleague, or a side task forked mid-phase), a **subagent** (for a tightly scoped task that can run AFK), or **`/compact`** (the default, at the bottom of the tree). Read [PHASE-BOUNDARIES.md](PHASE-BOUNDARIES.md) for the ordered decision tree.

## Design pack

Installed per project (`install.sh --pack design`, offered by `/setup-project` when there's a UI). Mostly model-invoked: the agent reaches for them while doing the work.

| When | Skills |
|---|---|
| Writing the design brief | **`ui-visual-direction`** (design read, three directions from different schools, 25 style recipes with real values) with **`ui-color`** and **`ui-typography`**; **`ui-library`** for the technical requirements |
| Building UI | **`ui-polish`** (owns press, stagger, easing, hover values), **`ui-layout`**, **`ui-accessibility`** (also whole forms), **`ui-wording`**, **`ui-avoid-generic`** as a passive gate, **`ui-from-mockup`** from a Figma file or image; motion with **`ui-motion`** (also dropped frames), **`ui-mobile`** for phone-native feel |
| Exploring and stress-testing | **`/ui-all-states`** renders every state of a component behind a switcher; **`ui-worst-case`** feeds it worst-case data; **`prototype`** for structural variants |
| Testing in the running app | **`ui-browser-test`**: two Playwright browsers in Docker, case by case, with screenshots and a results file; two users at once. `/build-task` runs it for UI work once `/setup-project` has set the browsers up |
| Reviewing | **`ui-review`**: the Interface axis `code-review` adds when a diff touches UI; also on its own for a screen or flow; **`ui-avoid-generic`** in audit mode for a removal-first audit |
| Signing off a stage | **`ui-screenshots`**: real captures, and an independent scorecard against a target |

## Standalone

- **`interview`**: the interview primitive itself, behind `/explore-idea`, `/write-blueprint`, and `/find-refactors`.
- **`prototype`**: throwaway code that answers one design question (does this state model feel right, what should this UI look like). Also the way to make a design brief concrete.
- **`research`**: a background agent that reads primary sources and leaves a cited Markdown file; take it into `/explore-idea`.
- **`/write-questionnaire`**: when the missing answer is in someone else's head (often the client's), it writes them a questionnaire. What comes back feeds `/explore-idea` or `/write-blueprint`.
- **`docker-dev`**: how the project runs locally in Docker (`./dev.sh`), and the rule that no package younger than five days gets installed. The agent reaches for it before any package command.
- **`manual-steps`**: an interactive bash script for steps only a human can take (provisioning, credentials, CI secrets, a third-party dashboard). The accounts list in the blueprint's technical requirements is often its input.
- **`write-agent-docs`**: how to write skills, `AGENTS.md`, and anything an agent reads. Use it when adapting a skill for this project.
