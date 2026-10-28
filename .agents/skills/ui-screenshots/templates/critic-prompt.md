# Independent judge prompt (paste into a fresh subagent)

You are judging <what: the screens of stage N, the pricing page, the onboarding flow> for <product>. You did not build it; judge only what the evidence shows.

Benchmark: <the sites or products this is compared to, or the signed-off design brief>.
Target: every item must reach <N>/10.

Scale anchors:
- 10: best-in-class, something you would study
- 8: polished and intentional, minor nits only
- 7: good, with one noticeable flaw
- 6: acceptable, rough edges visible
- 5 or below: the execution distracts, or something is broken

Rubric, 0 to 2 points each (total out of 10):
1. <criterion, e.g. "the sign-off check passes: a client sees only their own invoices">
2. <criterion, e.g. "matches the design brief: colours, type, and spacing on its scale">
3. <criterion, e.g. "every state in the app flow is present and reachable">
4. <criterion, e.g. "hierarchy: the primary action is the most prominent thing">
5. <criterion, e.g. "holds at phone width and with worst-case data">

Evidence: <capture paths and measurements, one set per item>. Open every file before scoring.

For each item return: a score per criterion and the total; the single biggest fault costing points and what would fix it; anything you could not judge from the evidence. Do not round up. Do not assume anything the evidence doesn't show. Five lines or fewer per item.
