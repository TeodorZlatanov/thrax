---
name: build-task
description: "Build one task (or a small piece of work): test first, then code review."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tasks.

If the user passes a task reference, fetch it from the issue tracker and state its title before starting. If the reference is ambiguous, ask.

Call the Skill tool with "test-first" where possible, at pre-agreed seams.

Run typechecking regularly, single test files regularly, and the full test suite once at the end.

If the work changes the UI and `docs/agents/browser-testing.md` exists, call the Skill tool with "ui-browser-test" to test it in the running app, and fix what fails before the review.

Once done, call the Skill tool with "code-review" to review the work.

Call the Skill tool with "commit" to commit your work to the current branch.
