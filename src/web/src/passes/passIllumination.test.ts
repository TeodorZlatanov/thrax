import { describe, expect, it } from "vitest";

import type { PassSummary } from "./passesApi";
import { passIllumination, passIlluminationChanges } from "./passIllumination";

function pass(sunlitAtAos: boolean, ...changes: [string, boolean][]): PassSummary {
  return {
    id: "plana-20261028T143210Z",
    station_id: "plana",
    aos: "2026-10-28T14:32:10Z",
    los: "2026-10-28T14:41:52Z",
    duration_s: 582,
    max_elevation_deg: 47,
    max_elevation_utc: "2026-10-28T14:37:00Z",
    aos_azimuth_deg: 337,
    aos_compass: "NNW",
    los_azimuth_deg: 135,
    los_compass: "SE",
    sunlit_at_aos: sunlitAtAos,
    illumination_changes: changes.map(([utc, sunlit]) => ({ utc, sunlit })),
    maintenance: null,
  };
}

describe("a pass's illumination", () => {
  it("is sunlit or eclipse throughout when nothing changes", () => {
    expect(passIllumination(pass(true))).toEqual({ icon: "sun", label: "Sunlit" });
    expect(passIllumination(pass(false))).toEqual({ icon: "moon", label: "Eclipse" });
  });

  it("names a change in the order it happens", () => {
    expect(passIllumination(pass(true, ["2026-10-28T14:36:02Z", false]))).toEqual({
      icon: "sunset",
      label: "Sunlit → eclipse",
    });
    expect(passIllumination(pass(false, ["2026-10-28T14:36:02Z", true]))).toEqual({
      icon: "sunrise",
      label: "Eclipse → sunlit",
    });
  });

  it("joins more than one change, with the sun-moon icon", () => {
    expect(
      passIllumination(pass(true, ["2026-10-28T14:34:00Z", false], ["2026-10-28T14:39:00Z", true])),
    ).toEqual({ icon: "sun-moon", label: "Sunlit → eclipse → sunlit" });
  });

  it("gives each change its time for the expanded row", () => {
    expect(
      passIlluminationChanges(
        pass(true, ["2026-10-28T14:36:02Z", false], ["2026-10-28T14:41:10Z", true]),
      ),
    ).toEqual(["Enters eclipse 14:36:02", "Leaves eclipse 14:41:10"]);
  });
});
