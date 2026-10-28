---
name: ui-screenshots
description: Capture real screenshots of interface work and score it against a fixed rubric with an independent judge. Use when showing UI progress, preparing evidence for a stage sign-off in docs/blueprint/plan.md, before claiming a visual change works, or when the user asks to score, rate, or bring a screen up to a target quality.
---

# UI Screenshots

Describing a visual change is not showing it. The human signs off a stage by looking, so give them real renders of the real app, and when quality is in question, a score they can trust because someone other than the builder gave it.

## Capture

If the project has browsers set up (`docs/agents/browser-testing.md` exists), capture through them as `ui-browser-test` describes; they already reach the app and hold its login. Otherwise use the bundled script (Node 22 or later, and Chrome or Chromium; set `CHROME=` if it isn't found):

```bash
node <this skill's directory>/scripts/capture.mjs <url> <out.png|out.jpg> ["<js step>" ...]
```

- Desktop is 1440 by 900 by default; `MOBILE=1` gives a 390 by 844 phone viewport at 2x. `WIDTH`, `HEIGHT`, and `SCALE` override.
- `WAIT_FOR="<js expression>"` waits until the app says it is ready; `SETTLE=<ms>` waits after load (3000 or more for WebGL). Each extra argument is a JS step run before the shot: click a tab, open a dialog, fill a form.
- It prints page errors, so a broken page is caught rather than photographed.
- Run captures one at a time, and save them in a gitignored folder (`qa/captures/` unless the project has a convention).

For any change with a before and after, capture **start, key moment, and result** with the same viewport and state. Reach states (empty, error, a long list) with a fixture, a URL flag, or a dev-only switch, never by describing them.

**Look at every image before using it.** A stray toast, a half-loaded font, the wrong state, or stale data means recapture: a picture that doesn't show what its caption claims is not evidence. Caption each one with what it proves, and label it honestly: a 390 by 844 headless capture is a phone-sized browser check, not a device test.

## Score to a bar

When the user names a target ("get it to 8 out of 10") or a stage needs a sign-off verdict:

1. **Fix the rubric before scoring.** Three to five criteria worth 0 to 2 points each, so the total is out of 10. Take them from the stage's sign-off check in `plan.md`, the PRD's done-when items, and the design brief. Measure what can be measured (contrast ratios, load time, tap target sizes) so scores don't drift with mood.
2. **Score the baseline** before changing anything; the before and after are the proof.
3. **Judge independently.** Hand the captures to a fresh subagent that didn't build the work, using [templates/critic-prompt.md](templates/critic-prompt.md): the rubric and the benchmark, never your hopes or earlier scores. Where two judges differ, take the lower score or reconcile the reasons.
4. **Never round up.** A 7.5 on an 8 bar is below the bar.
5. **Improve in rounds**, lowest item first and the criterion costing the most points within it. Re-capture and re-score with the same rubric and judge setup. Stop when every item meets the bar, or report an item as short with the reason and what it would take.

**Done when** the scorecard ([templates/scorecard.md](templates/scorecard.md)) is saved in the project (`qa/<stage-or-area>/scorecard.md`) with the rubric, before and after per item, the evidence paths, the judge setup, and the date. A bar a machine can check becomes a test, so it can't quietly regress.

## Stage sign-off packet

For a stage in `docs/blueprint/plan.md`, hand the human: the stage's sign-off check as written, the captures that walk through it, the scorecard if one was run, and anything you could not capture and why. They sign off; you record the result in the stage's status line only when they say so.
