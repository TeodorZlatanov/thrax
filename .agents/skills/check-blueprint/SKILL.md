---
name: check-blueprint
description: Six-box readiness check on the pre-build documents in docs/blueprint/. Use before breaking blueprinted work into tasks or starting to build it, or when the user asks whether the plan is ready, whether building can start, or what is missing from the blueprint.
---

# Check Blueprint

The six-box check runs before any building starts. A box is ticked only when its document exists, a human has signed it off, and it holds what the box promises. It runs in two passes: a mechanical one a script can do, then a judgement one only a reader can.

## 1. Mechanical pass

Run the bundled script from the repo root, passing the blueprint directory if `docs/agents/blueprint.md` names one other than `docs/blueprint`:

```bash
<this skill's directory>/scripts/check.sh [<blueprint-dir>]
```

It reports each box, any warnings (template placeholders left in, a document committed after its sign-off date), and a verdict. A box it leaves unticked stays unticked: the judgement pass only ever unticks, never ticks.

## 2. Judgement pass

Read every document the script ticked and hold it to its box. Untick it, with the reason, when the content falls short:

| Box | Ticked only if |
|---|---|
| 1. A feature list I've read and agreed to | Every feature names who uses it and has **Done when** items a reader can check by using the product. |
| 2. The tools it runs on, written down and fixed | Platform, hosting, and every connected system are named, with whose account each runs on. |
| 3. A map of every page and what each click does | Every PRD feature appears on a screen, every action lands somewhere, and every screen covers the states that can occur on it (loading, empty, error, success, no permission; see the `write-blueprint` skill's `templates/SCREEN-STATES.md`). |
| 4. A design brief that matches our brand | Colours, type, and the look of buttons and forms are given as concrete values, not adjectives. |
| 5. A plan for where client data lives and who sees it | Every stored data item names where it lives, who can see it, and who can change it, and the access table has no blank cells. |
| 6. A build order with points where I sign off | Every stage delivers something usable and ends in a concrete sign-off check, not "review progress". |

Also untick a document that contradicts another (a screen showing data the access table says that role can't see, a stage that delivers a feature the PRD doesn't list).

**Baseline documents** (`Basis: baseline` in the header) describe an existing product as a map. Items marked `(existing)` pass on a one-line description: an existing feature needs no **Done when** items, an existing screen needs no full state list, existing design values may be recorded as found in the code. Everything the current feature adds or changes is held to the full criteria above. Box 5 is never relaxed: every stored item, existing or new, names where it lives, who can see it, and who can change it. A baseline whose commit is far behind `HEAD` in the areas the feature touches gets a warning: the map may be stale there.

## 3. Verdict

Report a table of the six boxes (ticked or not, and why), then the verdict for the final count:

- **6 of 6**: there's a plan; building can start, one stage of `plan.md` at a time.
- **3 to 5**: get the missing ones written and signed off first. Name them.
- **0 to 2**: nobody has decided what's being built yet. Stop before anything gets made.

Box 5 overrides the count: while data and access is unticked, building does not start, whatever the other five say. If you were about to break work into tasks or implement it, stop there and tell the user what the blueprint needs.
