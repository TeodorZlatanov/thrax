import { describe, expect, it } from "vitest";

import type { CurrentElementSet, NoOrbitData } from "./flightDynamicsApi";
import { type OrbitDataBadge, orbitDataBadge } from "./orbitDataBadge";

const texts = (badge: OrbitDataBadge) => badge.lines.map((line) => line.text);

const fresh: CurrentElementSet = {
  kind: "element_set",
  source: "CelesTrak",
  catalogue_number: 69024,
  epoch: "2026-10-28T06:12:30.000000Z",
  fetched_at: "2026-10-28T08:00:00.000000Z",
  age_hours: 4.23,
  staleness: "nominal",
  last_attempt: {
    at: "2026-10-28T08:00:00Z",
    outcome: "success",
    message: "New element set stored",
  },
  next_fetch_at: "2026-10-28T10:00:00Z",
  mean_altitude_km: 502.0,
  inclination_deg: 97.3903,
  eccentricity: 0.00013417,
  raan_deg: 196.339,
  period_min: 94.658,
};

describe("orbitDataBadge", () => {
  it("names the source, epoch and age in hours when the elements are fresh", () => {
    expect(orbitDataBadge(fresh)).toEqual({
      level: "nominal",
      lines: [
        { text: "CelesTrak · 4.2 h old", tone: "plain" },
        { text: "Epoch 28 Oct 06:12 UTC", tone: "muted" },
      ],
    });
  });

  it("turns to warning with a plain caution over 3 days", () => {
    const badge = orbitDataBadge({ ...fresh, age_hours: 3.4 * 24, staleness: "warning" });

    expect(badge.level).toBe("warning");
    expect(texts(badge)).toContain(
      "Elements 3.4 days old: predictions may be off by several seconds",
    );
  });

  it("turns to alarm and says not to plan on the predictions over 7 days", () => {
    const badge = orbitDataBadge({ ...fresh, age_hours: 8 * 24, staleness: "alarm" });

    expect(badge.level).toBe("alarm");
    expect(texts(badge)).toContain("Elements 8 days old: don't plan passes on these predictions");
  });

  it("adds an amber line when CelesTrak couldn't be reached, keeping the staleness level", () => {
    const badge = orbitDataBadge({
      ...fresh,
      last_attempt: { at: "2026-10-28T12:00:04Z", outcome: "failure", message: "HTTP 503" },
    });

    expect(badge.level).toBe("nominal");
    expect(badge.lines).toContainEqual({
      text: "Couldn't reach CelesTrak at 12:00, using cached elements",
      tone: "warning",
    });
  });

  it("keeps the alarm level when the elements are both very old and CelesTrak is failing", () => {
    const badge = orbitDataBadge({
      ...fresh,
      age_hours: 8 * 24,
      staleness: "alarm",
      last_attempt: { at: "2026-10-28T12:00:04Z", outcome: "failure", message: "HTTP 503" },
    });

    expect(badge.level).toBe("alarm");
  });

  it("says when Thrax will retry when there is no orbit data at all", () => {
    const noData: NoOrbitData = {
      kind: "no_orbit_data",
      last_attempt: { at: "2026-10-28T12:00:00Z", outcome: "failure", message: "HTTP 503" },
      next_fetch_at: "2026-10-28T14:00:00Z",
    };

    expect(orbitDataBadge(noData)).toEqual({
      level: "inactive",
      lines: [
        { text: "No orbit data yet. Thrax will retry CelesTrak at 14:00 UTC.", tone: "plain" },
      ],
    });
  });
});
