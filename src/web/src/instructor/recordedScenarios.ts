/** `GET /api/ops/scenarios` as the running ops service answered it, with a broken file added. */
export const RECORDED_SCENARIOS: unknown = [
  {
    id: "quiet-day",
    title: "Quiet day",
    version: 1,
    purpose: "Fly a normal day of Passes at speed, with no Fault, to practise the routine.",
    length_hours: 24.0,
    faults: [],
    starts_at: "2026-10-29T23:40:00Z",
    problem: null,
    last_run_ended_at: null,
  },
  {
    id: "cold-night",
    title: "cold-night",
    version: null,
    purpose: null,
    length_hours: 12,
    faults: [],
    starts_at: null,
    problem: "fault 1: Faults come in Stage 21",
    last_run_ended_at: null,
  },
];
