# Screen states

Every screen in `app-flow.md` lists what happens in each state below that can occur on it. A state nobody designed still happens; it just happens badly.

| State | When it occurs | What the screen must do |
|---|---|---|
| Loading | Data or an action takes time | Under 100ms: nothing. 100ms to 1s: a subtle change or a skeleton shaped like the real content. 1 to 10s: a clear loading state, progress if measurable. Over 10s: progress, a time estimate, and a way to leave. Never a blank screen, never a layout jump when content lands. |
| Empty | There is nothing yet (first use, no results, everything done) | Say why it is empty and offer the next step ("Create your first invoice"), never a blank panel. |
| Error | Validation, permission, network, or server failure | Say what happened and what to do next, in plain words, next to its cause. Keep what the person typed. Offer retry for passing failures and another path for lasting ones. |
| Partial | Some data loaded, some failed or is still coming | Show what arrived; mark what didn't, with retry. |
| Success | An action completed | Confirm close to the action; offer undo where the action is reversible. |
| No permission | The person may not see or do this (see `data-and-access.md`) | Say so plainly and where to get access, or don't show the entry point at all. |
| Signed out | The session expired or was never there | Send them to sign in and bring them back to where they were. |

For forms: check a field's format when the person leaves it, required fields on submit, never while typing; on submit, move focus to the first problem.

Model a screen with many states as a small state machine: list the states, the events that move between them, and the impossible combinations (loading and error at once) the design must rule out.
