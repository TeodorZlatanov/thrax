import { describe, expect, it } from "vitest";

import { type Image, parseImages } from "./payloadApi";
import { viewCaption, viewStatus } from "./sentinelView";

const VIEW = {
  fetched_at: "2026-11-30T15:00:00Z",
  scene: { id: "S2A_T34TFN", at: "2026-11-20T09:28:43.719000Z", metres_per_pixel: 10 },
};

function image(changes: object = {}): Image {
  const [parsed] = parseImages([
    {
      number: 42,
      file_name: "IMG-000042-PAN",
      captured_at: "2026-11-30T14:02:07Z",
      size_bytes: 25_000_000,
      bands: "PAN",
      latitude_deg: 42.7,
      longitude_deg: 23.32,
      slant_range_km: 516.7,
      heading_deg: 192,
      body_rate_deg_s: 0.06,
      pointing_error_deg: 0.05,
      adcs_mode: "TARGET",
      state: "downlinked",
      deleted_at: null,
      downlinked_at: "2026-11-30T14:40:00Z",
      bucket_object: "payload/IMG-000042-PAN",
      off_nadir_deg: 4.1,
      rate_error_deg_s: 0.01,
      beyond_off_nadir_limit: false,
      blurred: false,
      off_target: false,
      too_dark: false,
      cloud_cover_pct: 34,
      sentinel_view: VIEW,
      ...changes,
    },
  ]);
  return parsed;
}

describe("whether an Image has a Sentinel-2 View", () => {
  it("is not said before the Image has come down", () => {
    expect(viewStatus(image({ downlinked_at: null, sentinel_view: null }))).toBeNull();
  });

  it("is a View once its scene is fetched, even after the Image is deleted onboard", () => {
    expect(viewStatus(image())).toEqual({ scene: VIEW.scene });
    expect(viewStatus(image({ state: "deleted" }))).toEqual({ scene: VIEW.scene });
  });

  it("says why there is none", () => {
    expect(viewStatus(image({ sentinel_view: null }))).toEqual({
      missing: "Sentinel-2 View not fetched yet",
    });
    expect(viewStatus(image({ sentinel_view: { ...VIEW, scene: null } }))).toEqual({
      missing: "No clear Sentinel-2 scene",
    });
    expect(
      viewStatus(image({ sentinel_view: null, latitude_deg: null, longitude_deg: null })),
    ).toEqual({ missing: "No footprint, so no Sentinel-2 View" });
  });

  it("refuses a View that isn't one", () => {
    expect(() => image({ sentinel_view: { scene: {} } })).toThrow("Not an Image catalogue");
  });
});

describe("a View's caption", () => {
  it("gives the scene's date, age and resolution, and the Copernicus notice with its year", () => {
    expect(viewCaption(image(), VIEW.scene, "6U")).toEqual({
      taken: "Sentinel-2, 20 Nov 2026 09:28 UTC · 10 days before this Image",
      resolution: "10 m a pixel. The imager's GSD here: 4.9 m.",
      notice: "Contains modified Copernicus Sentinel data 2026",
      alternative: "Sentinel-2 scene of the ground IMG-000042-PAN covered, 20 Nov 2026",
    });
  });

  it("counts a scene's age in the largest whole unit, and takes the year from the scene", () => {
    const taken = (at: string) => viewCaption(image(), { ...VIEW.scene, at }, "6U").taken;

    expect(taken("2026-11-29T09:28:00Z")).toContain("1 day before this Image");
    expect(taken("2026-11-30T09:28:00Z")).toContain("4 hours before this Image");
    expect(taken("2026-11-30T13:01:00Z")).toContain("1 hour before this Image");
    expect(taken("2026-11-30T13:32:00Z")).toContain("30 minutes before this Image");
    expect(viewCaption(image(), { ...VIEW.scene, at: "2025-12-30T09:28:00Z" }, "6U").notice).toBe(
      "Contains modified Copernicus Sentinel data 2025",
    );
  });

  it("gives a coarser View's resolution to a tenth of a metre", () => {
    expect(
      viewCaption(image(), { ...VIEW.scene, metres_per_pixel: 11.718 }, "6U").resolution,
    ).toContain("11.7 m a pixel");
  });
});
