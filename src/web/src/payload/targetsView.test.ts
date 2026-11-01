import { describe, expect, it } from "vitest";

import type { ImagingOpportunity, OpportunityList, Targets } from "./targetsApi";
import { areaRows, noOpportunityText, opportunityText } from "./targetsView";

const NOW = Date.parse("2026-10-30T07:00:00Z");

const TARGETS: Targets = {
  areas: [
    {
      id: "sofia",
      name: "Sofia",
      latitude_deg: 42.6977,
      longitude_deg: 23.3219,
      priority: 1,
      note: "City centre.",
    },
    {
      id: "longyearbyen",
      name: "Longyearbyen",
      latitude_deg: 78.2232,
      longitude_deg: 15.6267,
      priority: 3,
      note: null,
    },
  ],
  problems: [],
};

function opportunity(id: string, start: string, best: string, end: string): ImagingOpportunity {
  return {
    id,
    area_id: "sofia",
    start,
    end,
    best_at: best,
    off_nadir_deg: 12.34,
    sun_elevation_deg: 33.6,
  };
}

const ANSWER: OpportunityList = {
  kind: "opportunities",
  sim_clock_utc: "2026-10-30T07:00:00Z",
  element_set_epoch: "2026-10-27T23:00:01Z",
  off_nadir_limit_deg: 30,
  opportunities: [
    opportunity("past", "2026-10-30T06:00:00Z", "2026-10-30T06:00:40Z", "2026-10-30T06:01:20Z"),
    opportunity("next", "2026-10-30T09:13:22Z", "2026-10-30T09:14:02Z", "2026-10-30T09:14:42Z"),
    opportunity("later", "2026-10-31T08:50:00Z", "2026-10-31T08:50:40Z", "2026-10-31T08:51:20Z"),
  ],
};

describe("the Areas of Interest card", () => {
  it("gives each area its next opportunity still to end, and all of them", () => {
    const [sofia, longyearbyen] = areaRows(TARGETS, ANSWER, NOW);

    expect(sofia.next?.opportunity.id).toBe("next");
    expect(sofia.opportunities.map((each) => each.opportunity.id)).toEqual(["next", "later"]);
    expect(longyearbyen.next).toBeNull();
  });

  it("says an opportunity's best moment, countdown, angle and Sun", () => {
    const text = opportunityText(ANSWER.opportunities[1], NOW);

    expect(text).toMatchObject({
      when: "09:14:02 UTC",
      countdown: "in 2:14:02",
      offNadir: "12.3° off nadir",
      sun: "Sun 34°",
    });
    expect(opportunityText(ANSWER.opportunities[2], NOW).when).toBe("31 Oct 08:50:40 UTC");
  });

  it("says now while the window is open", () => {
    const open = Date.parse("2026-10-30T09:13:30Z");

    expect(opportunityText(ANSWER.opportunities[1], open).countdown).toBe("now");
  });

  it("says why an area has none", () => {
    expect(noOpportunityText(ANSWER)).toBe("No Imaging Opportunity in the next 7 days");
    expect(noOpportunityText(null)).toBe("Predicting…");
    expect(noOpportunityText({ kind: "computing", sim_clock_utc: "" })).toBe("Predicting…");
  });
});
