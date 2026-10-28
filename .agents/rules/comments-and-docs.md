---
paths:
  - "**/*"
---

# Comments, doc comments, and names

The code should read as a finished product, not as a changelog or a session log. New and changed code follows these rules. Existing code you didn't otherwise change stays as it is: rewriting it to match buries the real change in noise. Cleanup gets its own commit, or a `[DEBT]` issue when it is bigger.

## Comments explain why

Write a comment only for what the code can't say: a hidden constraint, a non-obvious invariant, a surprising choice, a workaround for a specific upstream bug (link the upstream issue). Put it next to the line it explains, and keep it short.

Skip:

- **Comments that restate the code.** If deleting the comment loses nothing, delete it.
- **Decorative dividers and section labels**: `# ----`, `// ====`, `# Helpers`, `// Types`. Functions, classes, and files already group code.
- **Process history**: plan or phase names, task or PR numbers, "previously", "the new approach", "as of this change", "renamed from". Git history records how the code got here; comments describe the code as it is. (Migrations, which describe a schema change, are the exception.)
- **Commented-out code.** Delete it; git keeps it.
- **TODOs without an owner.** A TODO names the issue that tracks it (`TODO(#123): ...`), or it becomes an issue instead.

## Doc comments

Every public or exported module, class, function, and type gets a doc comment, in the language's standard syntax, so editors and doc tools pick it up:

| Language | Syntax | Convention |
|---|---|---|
| Python | `"""..."""` docstring | PEP 257: a one-line summary in the imperative or a noun phrase, ending with a period |
| TypeScript, JavaScript | `/** ... */` | TSDoc / JSDoc on exports |
| Go | `// Name ...` | Starts with the identifier's name |
| Rust | `///` (items), `//!` (modules) | rustdoc |
| Others | The language's documented convention | |

What goes in it:

- **One sentence on what it is for**, and why when that isn't obvious from the name and types. Lead with the non-obvious: a constraint, an invariant, a side effect, a unit, what happens on failure.
- **No parameter and return inventories** (`Args:`, `Returns:`, `@param x the x`) that repeat what the signature and types already say. Document a parameter only to add something the type can't: a unit, a range, an ownership rule, an error it raises that a caller must handle.
- **No step-by-step narration** of the body, and no inventories of every endpoint, key, or table a module touches; those rot within a release.
- Private helpers get a doc comment only when their why isn't obvious.
- Public library APIs (code other teams or users import) may add `@example` usage when the call shape isn't obvious.

Good: `"""Return the user's active sessions, newest first; revoked sessions are excluded."""`
Bad: `"""Get sessions.\n\nArgs:\n    user_id (str): The user id.\nReturns:\n    list: The sessions."""`

## Names

Identifiers describe what the thing is or does. They never encode which plan, phase, or iteration produced them: no `handle_v2`, `NewAuthService`, `useNotesLegacy`, `test_feature_phase1`. (Real external versions, like `/api/v1`, are fine.) Once the old thing is gone, rename the new thing to the plain name.

In existing code, match the surrounding style first: a file that consistently does something one way keeps doing it that way until the whole file is migrated in its own change.

## When delegating

Subagents don't reliably load these rules. When you hand code-writing to another agent, tell it to read `.agents/rules/` first, or quote the rules that apply.
