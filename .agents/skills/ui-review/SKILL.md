---
name: ui-review
description: Review interface changes for the problems they introduced or regressed, across accessibility, layout, copy, typography, colour, UI polish, generic AI-design patterns, and drift from the signed-off design brief. Use when reviewing a diff, branch, or pull request that touches UI (it is code-review's Interface axis), or when the user asks to review a screen or flow.
---

# UI review

Review a change, not the whole codebase: the author is asking "did I make the interface worse?". Report what the change caused and stay mostly quiet about what it merely touched. Evidence, not taste: a density, radius, or voice you merely disagree with is not a finding; a value that departs from the signed-off design brief is.

This review is read-only. Edit nothing unless the user also asks you to fix the findings.

## 1. Resolve the scope

- **A change** (the usual case, and always when `code-review` called you): use the diff command you were given, or resolve one as [SCOPE-RESOLUTION.md](SCOPE-RESOLUTION.md) describes. Exclude lockfiles, generated output, and binaries, and name what you excluded.
- **A screen or flow** the user named: review it whole, including its empty, loading, error, and narrow-width states.

A changed file is evidence, not the subject. Expand each one to the surfaces it renders in: one hop to direct importers by default, a second hop only for design tokens, theme values, and shared primitives. Review at most five consumers and say how many you left unexpanded.

**Done when** you can list the files under review, the surfaces they reach, and what you excluded.

## 2. Load the bar

Read, where they exist:

- `docs/blueprint/design-brief.md`: the brand truth. Colours, type, spacing, radius, motion, and element states it fixes are requirements.
- `docs/blueprint/app-flow.md`: for each affected screen, the actions and the failure landings it promises.
- The project's own conventions: `.agents/rules/`, `AGENTS.md`, a design-system doc, tokens and theme files.

Name which you found. A documented convention settles matters of taste but never excuses an escalation trigger (step 5).

## 3. Domain pass

Call the Skill tool for each of these, in this order, so foundational failures aren't hidden by polish: "ui-accessibility", "ui-layout", "ui-wording", "ui-typography", "ui-color", "ui-polish". Apply each skill's rules and its "before you finish" checks to the surfaces in scope. Where a skill isn't available, mark that domain `Not reviewed`; never recreate its rules from memory.

Read the removed side of every hunk against [REMOVED-SIGNALS.md](REMOVED-SIGNALS.md): regressions are invisible in the post-change state.

Then call the Skill tool with "ui-avoid-generic", follow its audit mode (`AUDIT.md`), and hold the change to its classes (decorative stacking, template repetition, copy clutter, motion theatre, fake proof). Report only what this change added.

## 4. Rendered pass

Run it when the app can start (the run command is in `docs/agents/commands.md`). Capture each affected screen at desktop and phone widths (call the Skill tool with "ui-screenshots" for the capture script), including the app-flow states the change touches. Look at every capture, then critique it on seven dimensions, each as observation, problem, fix, rated pass, minor, or major:

| Dimension | Ask |
|---|---|
| Hierarchy | Is there one entry point, and is it the most important thing? Does the eye flow to the primary action? |
| Composition | Is weight balanced, whitespace consistent and on the spacing scale, grouping by proximity before containers? |
| Typography | Only defined scale steps, body text 16px or more, line length 45 to 75 characters, tokens rather than raw values? |
| Colour | Every pair at its WCAG ratio (state the measured value), status never carried by colour alone, no hues outside the brief? |
| Affordance | Do controls look interactive, show every state including focus, and is there a single primary action? |
| Density | Is the primary task's information first, with secondary detail disclosed progressively? |
| Brand | Do mood, copy voice, and every value match the design brief? |

[CRITIQUE-GUIDE.md](CRITIQUE-GUIDE.md) holds detailed rubrics and the common-issue catalogue. If the app can't run, mark the rendered pass **Not verified** and say why; a rendering claim backed only by source is not a finding.

## 5. Rank and consolidate

Every finding cites `path/to/file:line` (or the exact screen and state) and carries a status: `Introduced`, `Regression`, or `Pre-existing`. Severity:

- **HIGH**: blocks a task, misleads, hides content or controls, risks data loss, or repeats systemically.
- **MEDIUM**: meaningfully harms comprehension, efficiency, adaptability, or consistency.
- **LOW**: isolated polish.

These are **HIGH on sight**, never averaged down because the surface is minor: an interactive control with no accessible name; a keyboard-reachable control with no visible focus; something reachable by pointer but not keyboard; motion that ignores `prefers-reduced-motion`; content clipped or unreachable at 320px width or 200% zoom; text failing its contrast ratio; state or meaning carried by colour alone; a destructive action with no confirmation, undo, or distinct treatment; truncated content with no way to the full value; an error that names no way to recover; a value that contradicts the signed-off design brief on a shared token or component.

Propose the cheapest fix that works, in this order: delete, use the platform's native element, reuse an existing token or component, correct the value, and only then add something new. One root cause is one finding, listing every location. Report at most 15, triggers first; a short review is a valid result.

## 6. Report

Use [REVIEW-FORMAT.md](REVIEW-FORMAT.md): scope and coverage, one findings table ranked by severity then reach, the checks you ran and what you could not verify, a short pre-existing section, and the verdict:

- **Block**: an `Introduced` or `Regression` finding is HIGH.
- **Approve**: none is. MEDIUM and LOW findings stay listed as work to do. Name every `Not reviewed` domain in the verdict line.
