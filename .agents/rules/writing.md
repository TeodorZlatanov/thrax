---
paths:
  - "**/*.md"
  - "**/*.mdx"
  - "**/*.txt"
---

# Writing docs

One voice for everything people read: READMEs, docs, ADRs, issue and PR text. Human, direct, and plain.

- **Short sentences.** When a sentence grows past two clauses, split it. A paragraph is two to four sentences; a new paragraph is free.
- **No em dashes or double hyphens.** Where a sentence reaches for a dash, end it and start a new one, or use a comma, colon, or parentheses, whichever it actually wants.
- **Prose by default.** A list only for real parallel items, with parallel grammar. A table only for a real grid of facts, with at least two columns that compare something.
- **Concrete over abstract.** Say what happens, with the real command, file, or number. No filler ("it's important to note", "simply", "leverage", "robust").
- **No emojis.**
- **Use the project's words** from `GLOSSARY.md`.

## Docs stay current

The docs describe the system as it is. A change that makes a README, a doc, a diagram, or `AGENTS.md` wrong updates it in the same change, never later. A setup step that changed, a command that was renamed, an environment variable that was added: each one lands with the code that caused it.
