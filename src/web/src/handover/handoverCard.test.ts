import { describe, expect, it } from "vitest";

import type { Handover } from "./handoverApi";
import { handoverCardView } from "./handoverCard";

const EMPTY_REPORT: Handover["report"] = {
  passes: [],
  open_alarms: [],
  open_anomalies: [],
  commands_sent: [],
  commands_queued: [],
  schedule: [],
  notes: [],
};

const HANDOVER: Handover = {
  id: 1,
  covers_from: "2026-10-30T07:58:00Z",
  covers_to: "2026-10-31T07:57:00Z",
  report: {
    ...EMPTY_REPORT,
    open_alarms: [
      {
        spacecraft: "BALKAN-2-SIM",
        level: "WARN",
        subject: "Command failed: PING",
        raised_at: "2026-10-30T14:15:49Z",
        state: "UNACKNOWLEDGED",
      },
      {
        spacecraft: "BALKAN-2-SIM",
        level: "WARN",
        subject: "Command failed: TX_ON",
        raised_at: "2026-10-30T14:15:49Z",
        state: "UNACKNOWLEDGED",
      },
    ],
    open_anomalies: [
      { spacecraft: "BALKAN-2-SIM", number: 2, title: "Frames lost at Plana", state: "OPEN" },
    ],
  },
  summary: "Quiet night.",
  signed_at: "2026-10-31T07:58:12Z",
  read_at: null,
};

describe("S8's handover card", () => {
  it("names when it was signed, and counts what was still open", () => {
    expect(handoverCardView(HANDOVER, Date.parse("2026-10-31T08:30:00Z"))).toEqual({
      label: "Handover · signed 07:58 UTC",
      summary: "Quiet night.",
      alarms: "2 open alarms",
      anomalies: "1 open Anomaly",
    });
  });

  it("names the day of a handover signed before today, and says when nothing was open", () => {
    const view = handoverCardView(
      { ...HANDOVER, report: EMPTY_REPORT },
      Date.parse("2026-11-01T06:00:00Z"),
    );

    expect(view.label).toBe("Handover · signed 2026-10-31 07:58 UTC");
    expect([view.alarms, view.anomalies]).toEqual(["No open alarms", "No open Anomalies"]);
  });
});
