import { describe, expect, it } from "vitest";

import {
  captureRows,
  nextCapture,
  plannedCaptureMarks,
  outcomeChip,
  spaceLine,
  uplinkBlocked,
  uplinkConfirmation,
} from "./planView";
import type { DraftPlan, PlannedCapture } from "./plansApi";

const NOW = Date.parse("2026-10-31T08:00:00Z");

function capture(id: number, area: string, at: string, slew: string): PlannedCapture {
  return {
    id,
    area_id: area.toLowerCase(),
    area_name: area,
    latitude_deg: 42.6977,
    longitude_deg: 23.3219,
    opportunity_id: `${area.toLowerCase()}-1`,
    opportunity_start: at,
    opportunity_end: at,
    capture_at: at,
    bands: "PAN",
    command_ids: [],
    outcome: "waiting",
    image_number: null,
    size_bytes: 25_000_000,
    slew_at: slew,
  };
}

const DRAFT: DraftPlan = {
  id: 1,
  state: "draft",
  ending_adcs_mode: "NADIR",
  created_at: "2026-10-31T07:00:00Z",
  uplinked_at: null,
  captures: [
    capture(7, "Sofia", "2026-10-31T09:14:02Z", "2026-10-31T09:09:02Z"),
    capture(8, "Cape Town", "2026-10-31T09:16:00Z", "2026-10-31T09:11:00Z"),
  ],
  total_bytes: 50_000_000,
  free_bytes: 127_000_000_000,
  commands: [],
  problems: [
    {
      text: "Sofia at 09:14:02 and Cape Town at 09:16:00 overlap: the second slew starts before the first scene ends.",
      capture_ids: [7, 8],
    },
  ],
};

describe("the Imaging Plan card", () => {
  it("lists each capture with its time, size and slew, marking those in a problem", () => {
    const [sofia] = captureRows(DRAFT, NOW);

    expect(sofia).toEqual({
      id: 7,
      area: "Sofia",
      when: "09:14:02 UTC",
      bands: "PAN",
      size: "25 MB",
      slew: "Slew from 09:09:02",
      marked: true,
    });
  });

  it("weighs the plan against the free space", () => {
    expect(spaceLine(DRAFT)).toBe("50 MB of 127 GB free");
    expect(spaceLine({ ...DRAFT, free_bytes: null })).toBe("50 MB · free space not known yet");
  });

  it("disables Uplink plan with the first problem, or for an empty plan", () => {
    expect(uplinkBlocked(DRAFT)).toMatch(/^Sofia at 09:14:02 and Cape Town/);
    expect(uplinkBlocked({ ...DRAFT, problems: [] })).toBeNull();
    expect(uplinkBlocked({ ...DRAFT, captures: [], problems: [] })).toBe(
      "Add a capture from Areas of Interest first",
    );
  });

  it("counts the Commands in the confirmation and says when they go up", () => {
    const five = { ...DRAFT, commands: new Array(5).fill(null) };

    expect(uplinkConfirmation(five, true).title).toBe("Uplink 5 Commands to the Onboard Schedule?");
    expect(uplinkConfirmation(five, false).body).toMatch(/next-pass queue/);
  });

  it("says each capture's outcome", () => {
    const [one] = DRAFT.captures;
    expect(outcomeChip(one)).toEqual({ text: "Waiting", tone: "info" });
    expect(outcomeChip({ ...one, outcome: "captured", image_number: 42 })).toEqual({
      text: "Captured · IMG-000042-PAN",
      tone: "nominal",
    });
    expect(outcomeChip({ ...one, outcome: "missed" })).toEqual({ text: "Missed", tone: "warning" });
  });
});

describe("the PAYLOAD card's next capture", () => {
  it("names the soonest waiting capture still to come", () => {
    const [sofia, cape] = DRAFT.captures;
    const plans = {
      draft: { ...DRAFT, captures: [] },
      uplinked: [
        { ...DRAFT, state: "uplinked" as const, captures: [cape] },
        {
          ...DRAFT,
          state: "uplinked" as const,
          captures: [{ ...sofia, outcome: "captured" as const }],
        },
      ],
    };

    expect(nextCapture(plans, NOW)).toBe("Next capture CAPE TOWN in 1:16:00");
    expect(nextCapture(plans, Date.parse("2026-10-31T09:20:00Z"))).toBeNull();
    expect(nextCapture(null, NOW)).toBeNull();
    expect(plannedCaptureMarks(plans, NOW)).toEqual([
      { longitudeDeg: 23.3219, latitudeDeg: 42.6977, label: "CAPE TOWN 09:16" },
    ]);
  });
});
