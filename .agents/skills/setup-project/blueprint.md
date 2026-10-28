# Blueprint

The six pre-build documents (`/write-blueprint` writes them, `check-blueprint` gates on them) live in `<docs/blueprint/>`.

- **Mode:** <whole product: every document describes the whole product | per feature: features update the documents they touch, on top of a baseline that describes the existing product (written by `/write-blueprint` before the first feature)>
- **Signed off by:** <name and role of the person who signs off, e.g. "the client, Jane Doe" or "me, as product owner">
- **Gate:** run `check-blueprint` before `/create-tasks` or `/build-task` on any work that adds or changes features, screens, stored data, roles, or integrations. Bug fixes and changes that touch none of those skip the gate.
