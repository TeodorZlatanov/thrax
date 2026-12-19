// Answers recorded from the ops service on 2026-10-31, driving the real app on the test database:
// three Anomalies, AN-0001 investigated with a view and three links, AN-0003 closed.
export const RECORDED_ANOMALIES = {
  anomalies: [
    {
      number: 1,
      title: "Battery cold after HEATER OFF",
      state: "INVESTIGATING",
      opened_at: "2026-10-31T09:00:00Z",
      changed_at: "2026-10-31T09:15:00Z",
      mission: "live",
    },
    {
      number: 2,
      title: "Frames lost at Plana",
      state: "OPEN",
      opened_at: "2026-10-31T09:05:00Z",
      changed_at: "2026-10-31T09:05:00Z",
      mission: "live",
    },
    {
      number: 3,
      title: "Command failed: TX_OFF",
      state: "CLOSED",
      opened_at: "2026-10-31T09:10:00Z",
      changed_at: "2026-10-31T09:25:00Z",
      mission: "live",
    },
  ],
  investigating: {
    number: 1,
    title: "Battery cold after HEATER OFF",
    state: "INVESTIGATING",
    opened_at: "2026-10-31T09:00:00Z",
    changed_at: "2026-10-31T09:15:00Z",
    mission: "live",
    description: "Fell to -2 °C.",
    resolution: null,
    views: [
      {
        parameter: "BAT_T",
        start: "2026-10-31T03:10:00Z",
        end: "2026-10-31T04:10:00Z",
        id: 1,
        added_at: "2026-10-31T09:20:00Z",
      },
    ],
    links: [
      {
        kind: "alarm",
        target: "/BALKAN2/BAT_T@2026-10-31T03:40:02Z",
        label: "WARN · BAT_T -2.0 °C · 03:40:02",
        id: 1,
        added_at: "2026-10-31T09:20:00Z",
      },
      {
        kind: "entry",
        target: "2026-10-31/812",
        label: "HEATER OFF · COMPLETED · 03:12:40",
        id: 2,
        added_at: "2026-10-31T09:20:00Z",
      },
      {
        kind: "run",
        target: "4",
        label: "Safe mode recovery v1 · COMPLETED",
        id: 3,
        added_at: "2026-10-31T09:20:00Z",
      },
    ],
    changes: [
      {
        at: "2026-10-31T09:00:00Z",
        state: "OPEN",
        resolution: null,
      },
      {
        at: "2026-10-31T09:15:00Z",
        state: "INVESTIGATING",
        resolution: null,
      },
    ],
  },
  closed: {
    number: 3,
    title: "Command failed: TX_OFF",
    state: "CLOSED",
    opened_at: "2026-10-31T09:10:00Z",
    changed_at: "2026-10-31T09:25:00Z",
    mission: "live",
    description: "",
    resolution: "Timed out between passes",
    views: [],
    links: [],
    changes: [
      {
        at: "2026-10-31T09:10:00Z",
        state: "OPEN",
        resolution: null,
      },
      {
        at: "2026-10-31T09:25:00Z",
        state: "CLOSED",
        resolution: "Timed out between passes",
      },
    ],
  },
};
