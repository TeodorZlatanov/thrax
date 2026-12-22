/** ops's answer for two spacecraft that want Svalbard at once, for the tests. */
export const RECORDED_PLAN = {
  kind: "plan",
  at: "2026-12-22T12:00:00Z",
  until: "2026-12-23T12:00:00Z",
  conflicts: [
    {
      id: "one",
      station_id: "svalbard",
      overlap_start: "2026-12-22T13:04:00Z",
      overlap_end: "2026-12-22T13:10:00Z",
      passes: [
        {
          spacecraft: 69024,
          pass_id: "svalbard-a",
          aos: "2026-12-22T13:00:00Z",
          los: "2026-12-22T13:10:00Z",
          max_elevation_deg: 45,
          points: { priority: 20, waiting: 15, without_contact: 0, quality: 10, total: 45 },
        },
        {
          spacecraft: 62611,
          pass_id: "svalbard-b",
          aos: "2026-12-22T13:04:00Z",
          los: "2026-12-22T13:16:00Z",
          max_elevation_deg: 27,
          points: { priority: 40, waiting: 0, without_contact: 10, quality: 8, total: 58 },
        },
      ],
      gets_the_station: 62611,
      decided_by: "points",
      stands: 69024,
    },
  ],
  approved: null,
  passes: [
    {
      spacecraft: 69024,
      pass_id: "svalbard-a",
      station_id: "svalbard",
      aos: "2026-12-22T13:00:00Z",
      los: "2026-12-22T13:10:00Z",
      served: [{ start: "2026-12-22T13:00:00Z", end: "2026-12-22T13:04:00Z" }],
    },
    {
      spacecraft: 62611,
      pass_id: "svalbard-b",
      station_id: "svalbard",
      aos: "2026-12-22T13:04:00Z",
      los: "2026-12-22T13:16:00Z",
      served: [{ start: "2026-12-22T13:04:00Z", end: "2026-12-22T13:16:00Z" }],
    },
  ],
  spacecraft: [
    {
      spacecraft: 69024,
      priority: "NORMAL",
      waiting_known: true,
      first_to_arrive: { passes: 1, minutes: 10, longest_gap_h: 22.8 },
      planned: { passes: 1, minutes: 4, longest_gap_h: 22.9 },
    },
    {
      spacecraft: 62611,
      priority: "HIGH",
      waiting_known: false,
      first_to_arrive: { passes: 1, minutes: 6, longest_gap_h: 22.7 },
      planned: { passes: 1, minutes: 12, longest_gap_h: 22.7 },
    },
  ],
};
