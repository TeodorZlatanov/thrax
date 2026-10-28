# Blueprint

The six pre-build documents (`/write-blueprint` writes them, `check-blueprint` gates on them) live in `docs/blueprint/`. They are **local only**: gitignored, never committed, but still the source of truth for what gets built.

- **Mode:** whole product, written one milestone at a time. Each new milestone updates the documents it touches and adds its stages to `plan.md`.
- **Signed off by:** the project owner, recorded as a date only (`Signed off by: YYYY-MM-DD`), never a name.
- **Gate:** run `check-blueprint` before `/create-tasks` or `/build-task` on any work that adds or changes features, screens, stored data, roles, or integrations. Bug fixes and changes that touch none of those skip the gate.
