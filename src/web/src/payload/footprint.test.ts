import { describe, expect, it } from "vitest";

import { footprint, footprintSideKm, gsdM, recentFootprints } from "./footprint";
import { parseImages } from "./payloadApi";

const [IMAGE] = parseImages([
  {
    number: 1,
    file_name: "IMG-000001-PAN",
    captured_at: "2026-10-31T14:02:07Z",
    size_bytes: 25_000_000,
    bands: "PAN",
    latitude_deg: 42.7,
    longitude_deg: 23.32,
    slant_range_km: 500,
    heading_deg: 0,
    body_rate_deg_s: 0.06,
    pointing_error_deg: 0.05,
    adcs_mode: "NADIR",
    state: "onboard",
    deleted_at: null,
    downlinked_at: null,
    bucket_object: null,
    off_nadir_deg: 0.25,
    rate_error_deg_s: 0.0125,
    beyond_off_nadir_limit: false,
    blurred: false,
    off_target: false,
    too_dark: false,
    cloud_cover_pct: null,
    sentinel_view: null,
  },
]);

describe("an Image's footprint", () => {
  it("is the swath across: 19.4 km at 500 km, as the maker gives it", () => {
    expect(footprintSideKm(500, "6U")).toBeCloseTo(19.42, 2);
  });

  it("is narrower and finer for the 16U: 14.0 km at 1.5 m a pixel, as EnduroSat gives BALKAN-1", () => {
    expect(footprintSideKm(500, "16U")).toBeCloseTo(14.0, 1);
    expect(gsdM(500, "16U")).toBeCloseTo(1.5, 2);
  });

  it("is a closed square on the footprint centre, a side along the heading", () => {
    const square = footprint(IMAGE, "6U");
    const halfLat = 19.42 / 2 / 111.32;
    const halfLon = 19.42 / 2 / (111.32 * Math.cos((42.7 * Math.PI) / 180));

    expect(square?.outline).toHaveLength(5);
    expect(square?.outline[0]).toEqual(square?.outline[4]);
    const [first, second] = square?.outline ?? [];
    expect(first[0]).toBeCloseTo(23.32 - halfLon, 4);
    expect(first[1]).toBeCloseTo(42.7 + halfLat, 4);
    expect(second[0]).toBeCloseTo(23.32 + halfLon, 4);
    expect(second[1]).toBeCloseTo(42.7 + halfLat, 4);
  });

  it("turns with the heading, and is none for an Image off the Earth", () => {
    const southbound = footprint({ ...IMAGE, heading_deg: 180 }, "6U");

    expect(southbound?.outline[0][1]).toBeCloseTo(42.7 - 19.42 / 2 / 111.32, 4);
    expect(footprint({ ...IMAGE, latitude_deg: null, longitude_deg: null }, "6U")).toBeNull();
  });

  it("is drawn for the last 24 hours only", () => {
    const now = Date.parse("2026-10-31T15:00:00Z");
    const older = { ...IMAGE, number: 2, captured_at: "2026-10-30T14:00:00Z" };

    expect(recentFootprints([IMAGE, older], now, "6U").map((each) => each.number)).toEqual([1]);
  });
});
