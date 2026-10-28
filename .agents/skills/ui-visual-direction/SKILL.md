---
name: ui-visual-direction
description: Choose a visual direction for a product and turn it into concrete design brief values (colour roles, type, spacing, radius, shadow, motion). Use when drafting or revising docs/blueprint/design-brief.md, when the user names a style to match ("make it feel like Linear"), has no clear direction yet, or is extending or redesigning an existing interface.
---

# UI Visual Direction

The design brief keeps the tenth screen as on brand as the first. This skill gets it from "make it look good" to values a builder can't misread. Picking aesthetics in a vacuum is what produces the generic look every generated site shares; anchor every choice in the product's own context, a named reference, or a direction the user picked.

Write the result into `docs/blueprint/design-brief.md` (or where `docs/agents/blueprint.md` puts the blueprint). The brief stays `Status: draft` until a human signs it off through `/write-blueprint`.

## 1. Gather design context

Take it in this order; stop as soon as one gives you enough:

1. **What the user or client supplied**: brand guidelines, logo files, screenshots, a Figma file, a site they like. Read them thoroughly and extract values.
2. **The existing product**: tokens, theme files, and components in the codebase. Code beats screenshots: extract real values instead of guessing from pixels.
3. **A named anchor** ("Linear-style", "Aesop feeling", "MUJI quiet"): read only that recipe, `references/style-recipes/<anchor>.md`. [INDEX.md](references/style-recipes/INDEX.md) lists the 25 recipes by school, by best fit, and by mode.
4. **Nothing at all**: go to step 3 and offer directions.

For branded work, the logo and real product imagery are what make a brand recognisable, more than any hex value. A logo that can't be sourced is a question for the user, never a coloured rectangle.

**Existing interface:** classify the work as Extension, Redesign (preserve), or Redesign (overhaul) using [redesign-protocol.md](references/redesign-protocol.md) before choosing anything, and say which. In Extension mode the new screens must be indistinguishable from the existing ones, so the brief records what exists rather than inventing.

## 2. Read the brief

Summarise the product in a **design read**: artifact type, audience, visual language (a specific family, never "modern and clean"), mode, and the five dials (visual variance, motion intensity, information density, asset dependence, brand fidelity, each 1 to 10). [design-calibration.md](references/design-calibration.md) gives the inference bands and how to resolve dials that conflict. The dials are decisions, not decoration: each one must change something in the values you pick.

## 3. Offer three directions when there is no anchor

Don't ask ten taste questions. Propose **three directions from different schools** in [design-directions.md](references/design-directions.md) (never two from the same row, or the contrast that makes the choice meaningful collapses). For each: a named designer or studio reference, two lines on why it fits this product, and three or four signature cues (colour, type, layout, motion). Let the user pick; then read two or three recipes from that school for concrete starting values.

When the choice can't be made on paper, call the Skill tool with "prototype" to render the directions as switchable UI variants on one route.

## 4. Write the values into the brief

Fill every section of the design brief with concrete values, never adjectives:

| Brief section | Comes from |
|---|---|
| Colours | The recipe or the brand, extended with derived shades rather than new hues. Call the Skill tool with "ui-color" for the ramp, semantic role tokens, and measured contrast. |
| Type | The recipe's families and a real scale. Call the Skill tool with "ui-typography" for the scale steps, line heights, and measure. |
| Layout | Spacing unit and steps, maximum width, breakpoints, radius steps, shadow levels. |
| Elements | Every state of buttons, forms, links, tables, cards, empty, loading, and error states, and the motion timing they share (`ui-polish` owns press, stagger, and easing values). |
| References | The recipe file and any reference sites, with what to take from each and what to avoid. |

Then check the draft against [failure-patterns.md](references/failure-patterns.md) for this kind of artifact (marketing page, dashboard, portal) and against the ui-avoid-generic gates if that skill is available. A pattern listed there is acceptable only where the brand itself uses it.

**Done when** every row of the colour table has a value and a use, body and control text pass WCAG AA on their backgrounds, every element in the Elements section names its states, and the brief cites what each choice came from.

## 5. Hand back

Tell the user what the brief now decides and what is still open (those go under its `## Open questions`). Sign-off happens through `/write-blueprint`; never mark the brief signed off yourself.
