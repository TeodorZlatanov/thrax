import { describe, expect, it } from "vitest";

import { parsePassDetail } from "./passesApi";

const DETAIL = {
  kind: "pass",
  id: "dubbo-20261029T121000Z",
  station_id: "dubbo",
  aos: "2026-10-29T12:10:00Z",
  los: "2026-10-29T12:20:00Z",
  duration_s: 600,
  max_elevation_deg: 58.2,
  max_elevation_utc: "2026-10-29T12:15:00Z",
  aos_azimuth_deg: 315.4,
  aos_compass: "NW",
  los_azimuth_deg: 135.1,
  los_compass: "SE",
  sunlit_at_aos: true,
  illumination_changes: [],
  maintenance: null,
  ground_track: [
    { utc: "2026-10-29T12:10:00Z", latitude_deg: -25.1, longitude_deg: 140.2 },
    { utc: "2026-10-29T12:20:00Z", latitude_deg: -40.3, longitude_deg: 155.9 },
  ],
  sky_path: [
    { utc: "2026-10-29T12:10:00Z", azimuth_deg: 315.4, elevation_deg: 5 },
    { utc: "2026-10-29T12:20:00Z", azimuth_deg: 135.1, elevation_deg: 5 },
  ],
};

function withSkyPath(skyPath: unknown): unknown {
  return { ...DETAIL, sky_path: skyPath };
}

describe("parsePassDetail", () => {
  it("accepts a pass with its ground track and sky path", () => {
    expect(parsePassDetail(DETAIL).sky_path).toHaveLength(2);
  });

  it("accepts a pass over a maintenance window, and refuses a window without its end", () => {
    const maintenance = {
      start: "2026-10-29T12:00:00Z",
      end: "2026-10-29T14:00:00Z",
      reason: "Antenna service",
    };
    expect(parsePassDetail({ ...DETAIL, maintenance }).maintenance).toEqual(maintenance);
    expect(() =>
      parsePassDetail({ ...DETAIL, maintenance: { ...maintenance, end: undefined } }),
    ).toThrow(/unexpected pass response/);
    expect(() => parsePassDetail({ ...DETAIL, maintenance: undefined })).toThrow(
      /unexpected pass response/,
    );
  });

  it.each([
    ["is missing", undefined],
    ["isn't a list", { utc: "2026-10-29T12:10:00Z", azimuth_deg: 315.4, elevation_deg: 5 }],
    ["has a point without an azimuth", [{ utc: "2026-10-29T12:10:00Z", elevation_deg: 5 }]],
    [
      "has a text elevation",
      [{ utc: "2026-10-29T12:10:00Z", azimuth_deg: 315.4, elevation_deg: "5" }],
    ],
    [
      "has an elevation past 90°",
      [{ utc: "2026-10-29T12:10:00Z", azimuth_deg: 0, elevation_deg: 91 }],
    ],
    ["has a point with no time", [{ azimuth_deg: 315.4, elevation_deg: 5 }]],
    ["has a time that isn't one", [{ utc: "soon", azimuth_deg: 315.4, elevation_deg: 5 }]],
    ["has a point that isn't an object", [null]],
  ])("refuses a sky path that %s", (_, skyPath) => {
    expect(() => parsePassDetail(withSkyPath(skyPath))).toThrow(/unexpected pass response/);
  });
});
