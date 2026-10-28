---
name: write-blueprint
description: Draft or update the six pre-build documents (product requirements, technical requirements, app flow, design brief, data and access, build plan) from what has been discussed, then run the six-box check.
argument-hint: "The whole product, or one feature to blueprint"
disable-model-invocation: true
---

# Write Blueprint

When building is fast, nobody stops to decide what is being built, so the decisions get made halfway through by whoever is typing. The **blueprint** is six documents that each answer a question someone would otherwise guess at. They are drafted by the agent and **signed off** by a human before building starts. Decide on paper, then build.

Synthesise, never invent. Work from the conversation so far (ideally a `/explore-idea` session) and from the codebase. A decision nobody has made goes under the document's `## Open questions` as an unticked `- [ ]` item, never into the body as a guess: an open question keeps that document's box unticked, which is the point.

The reader who signs off may not be a developer. Write plain language a client can say yes or no to. Agent-precise detail (seams, module interfaces, file paths) belongs in the spec and tasks that come after, not here. Use the domain terms from `GLOSSARY.md` where it exists.

## The six documents

Read `docs/agents/blueprint.md` if it exists: it sets the location, the mode, and who signs off. Otherwise the documents live in `docs/blueprint/`. Write them in this order, because each builds on the ones before it:

| # | File | Answers | Template |
|---|---|---|---|
| 1 | `prd.md` | What does it do, feature by feature, and what counts as done? | [PRD.md](templates/PRD.md) |
| 2 | `tech.md` | What does it run on, where is it hosted, what does it connect to? | [TECH.md](templates/TECH.md) |
| 3 | `app-flow.md` | What happens on every screen and after every click, including when something goes wrong? | [APP-FLOW.md](templates/APP-FLOW.md) |
| 4 | `design-brief.md` | How does every screen look, so the tenth matches the first? | [DESIGN-BRIEF.md](templates/DESIGN-BRIEF.md) |
| 5 | `data-and-access.md` | What data is kept, where, and who can see and change each part? | [DATA-AND-ACCESS.md](templates/DATA-AND-ACCESS.md) |
| 6 | `plan.md` | What gets built in what order, and where does the human sign off? | [PLAN.md](templates/PLAN.md) |

The documents cross-reference by ID: features `F1`, screens `S1`, data items `D1`, stages `1`. Keep IDs stable once a document is signed off; retire an ID rather than reuse it.

**Data and access is the one never to skip.** A screen that looks wrong is fixed in an afternoon; client data visible to the wrong people is a conversation with your clients. Every data item names where it lives, who can see it, and who can change it. If personal or client data is involved and access is undecided, that open question goes at the top of the document's open questions.

## Three modes

- **Whole product** (a new project, or the user asked for the whole thing): write all six.
- **Baseline** (an existing codebase with no blueprint yet, before its first feature): write all six describing the product **as it exists**, so later features have something to change. Each header carries `Basis: baseline, describes the code at <commit sha>`. Write it as a map: breadth first, one line per existing feature, screen, and data item, marked `(existing)`; detail only where the code is complex, risky, or about to change. Source everything from the code and say where: routes and pages for `app-flow.md`, the schema and migrations for `data-and-access.md` (every stored item, who can read and change it, as the code enforces it today), dependencies and deployment config for `tech.md`, tokens and theme files for `design-brief.md`, the README and the features in code for `prd.md`. Where the code and what people believe disagree, that is an open question, not a guess. Sign-off means "accurate enough to build on", and `plan.md` holds only the first feature's stages. Then continue straight into that feature as below.
- **One feature** (a signed-off blueprint or baseline exists): update only the documents the feature touches. A feature always lands in `prd.md` and gets a stage in `plan.md`; it touches `app-flow.md` if it adds or changes screens, `data-and-access.md` if it stores new data or changes who sees existing data, `tech.md` if it adds a platform, host, or integration, and `design-brief.md` if it needs a component the brief doesn't cover. Say which documents you left alone and why.

Any document you change goes back to `Status: draft` with its sign-off line cleared: a changed document needs a fresh sign-off.

## Steps

1. **Gather.** Read the conversation, the argument, any existing blueprint, `GLOSSARY.md`, and the ADRs in `docs/adr/`. In an existing codebase with no blueprint, start with the baseline (above) before the feature: nothing can be changed on paper until it is described.

   Check whether the design pack is installed: `.agents/skills/ui-review/` exists. If the product has screens and the pack is missing, stop before drafting and tell the user: the design brief would be written without `ui-visual-direction`, so it would hold fewer concrete values. Recommend installing it (`~/src/agent-kit/scripts/install.sh . --pack design`; ask the user where the kit is if it isn't there), then starting a new session so the skills load. Carry on without it only if the user says so, and note in the design brief's open questions that it was written without the pack.

   **Done when** you can name, for each of the six documents, the decisions you have and the ones you don't, and whether the design pack is installed.

2. **Close the biggest gaps first.** If two or more documents would be mostly open questions, the thinking isn't done yet: call the Skill tool twice, for "interview" and "glossary-and-decisions", aimed at those gaps, then come back. Otherwise carry on; a few open questions are normal.

3. **Draft.** Copy each template's structure into the document and fill every section from decisions already made. Drop optional sections that don't apply, and say so in one line rather than leaving them empty.

   Each document has skills that make it better. Call the Skill tool for each one that is installed, while drafting the document it serves:

   | Document | Skills |
   |---|---|
   | `prd.md` | "glossary-and-decisions": feature and role names use the glossary's terms, and a hard-to-reverse product decision becomes an ADR. "research": facts the product depends on (a regulation, a competitor's behaviour, a market norm), from primary sources. When the missing answers are in someone else's head (often a client's), tell the user `/write-questionnaire` can collect them. |
   | `tech.md` | "research": every claim that decides the choice (a service's limits, pricing, a library's maintenance and licence), checked at the source. "ui-library": frontend libraries. "docker-dev": whether local dev runs in Docker, and that every version chosen is at least five days old. "glossary-and-decisions": the stack and hosting choices are ADRs. "container-images" and "release" (its setup file): how it ships and deploys, when it runs on a server. |
   | `app-flow.md` | Read [SCREEN-STATES.md](templates/SCREEN-STATES.md) (always). "ui-wording": error, empty, and confirmation copy. "ui-accessibility": what every flow needs to work by keyboard and screen reader, and how forms validate (its `form-layout.md`). "ui-mobile": phone-specific flows (sheets, safe areas, back gestures) when the product is used on phones. |
   | `design-brief.md` | "ui-visual-direction": the direction and the concrete values (it calls "ui-color" and "ui-typography"); in an existing UI it records what exists. "ui-polish": the radius, shadow, press, and motion values it owns. "ui-accessibility": contrast targets, focus rings, minimum hit areas, and reduced motion as requirements. |
   | `data-and-access.md` | "glossary-and-decisions": data items use the glossary's names; retention, residency, and deletion choices are ADRs. "research": the rules that apply to the data (GDPR, payments, health), from primary sources. The security rules in `.agents/rules/code.md`, when present: access is enforced on the server for every operation. |
   | `plan.md` | "module-design": the seams the first stage should test through, so stage 1 is a thin slice through every layer. |

   In a new project, `/setup-project` creates the app skeleton (the five-day package setting, the stack from `tech.md`, working lint, typecheck, and test commands) after sign-off, so stage 1 of `plan.md` starts on features.

   **Done when** every section holds either a decision or a matching open question, and no template placeholder (`<...>`) is left.

4. **Present.** Give the user one line per document: what it decides, how many open questions it carries. Ask them to read the documents themselves. Answers to open questions go back into the bodies, ticking or deleting the question.

5. **Sign off.** Only a human signs off. When the user says a document is signed off, write `Status: signed off` and `Signed off by: <their name>, <YYYY-MM-DD>` into its header. Never mark a document signed off on your own judgement, and never treat "looks good" about one document as sign-off of the others.

6. **Check.** Call the Skill tool with "check-blueprint" and show its verdict.

## After the blueprint

In a new project, run `/setup-project` once the blueprint is signed off: it creates the app skeleton from `tech.md` and sets everything up against real commands. With six of six boxes ticked, building can start, one stage of `plan.md` at a time: `/write-spec` for the stage (citing the blueprint IDs it covers), `/create-tasks`, then `/build-task` or `/build-spec`. When a stage's tasks are done, the human runs that stage's sign-off check before the next stage starts, and its status in `plan.md` records the result.

Sign-off is a natural phase boundary. The signed-off documents are now the primary source for what is being built, so clearing the context afterwards loses little.
