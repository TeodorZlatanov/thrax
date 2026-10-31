import { describe, expect, it } from "vitest";

import { parseImages } from "./payloadApi";
import {
  capturedText,
  fillPercent,
  footprintText,
  imagesToday,
  sizeText,
  stateText,
  storeView,
} from "./payloadView";

const IMAGE = {
  number: 1,
  file_name: "IMG-000001-PAN",
  captured_at: "2026-10-31T14:02:07Z",
  size_bytes: 25_000_000,
  bands: "PAN",
  latitude_deg: 42.7,
  longitude_deg: 23.32,
  slant_range_km: 512.5,
  heading_deg: 192.25,
  body_rate_deg_s: 0.0625,
  pointing_error_deg: 0.5,
  adcs_mode: "NADIR",
  state: "onboard",
  deleted_at: null,
};

describe("the Image catalogue", () => {
  it("takes the ops service's Images, and refuses anything else", () => {
    const [image] = parseImages([IMAGE]);

    expect(image.file_name).toBe("IMG-000001-PAN");
    expect(() => parseImages([{ ...IMAGE, bands: "RGB" }])).toThrow("Not an Image catalogue");
    expect(() => parseImages({})).toThrow("Not an Image catalogue");
  });

  it("says each Image's size, time, footprint and state as S15 shows them", () => {
    const [image] = parseImages([IMAGE]);
    const [southWest] = parseImages([{ ...IMAGE, latitude_deg: -33.9, longitude_deg: -70.6 }]);
    const [offEarth] = parseImages([
      { ...IMAGE, latitude_deg: null, longitude_deg: null, state: "deleted" },
    ]);

    expect(
      [25_000_000, 200_000_000, 1_250_000_000, 128_000_000_000].map((bytes) => sizeText(bytes)),
    ).toEqual(["25 MB", "200 MB", "1.3 GB", "128 GB"]);
    expect(capturedText(image.captured_at)).toBe("31 Oct 14:02:07 UTC");
    expect(footprintText(image)).toBe("42.70° N 23.32° E");
    expect(footprintText(southWest)).toBe("33.90° S 70.60° W");
    expect(footprintText(offEarth)).toBe("Off the Earth");
    expect([stateText(image), stateText(offEarth)]).toEqual(["Onboard", "Deleted"]);
  });
});

describe("the Payload Store's summaries", () => {
  it("count the Images of the UTC day, and show the fill as a whole percent", () => {
    const images = parseImages([
      IMAGE,
      { ...IMAGE, number: 2, captured_at: "2026-10-31T23:59:59Z" },
      { ...IMAGE, number: 3, captured_at: "2026-10-30T23:59:59Z" },
    ]);

    expect(imagesToday(images, Date.parse("2026-10-31T09:00:00Z"))).toBe(2);
    expect([0, 0.02, 2.52, 85.5].map((fill) => fillPercent(fill))).toEqual(["0", "<1", "3", "86"]);
  });
});

describe("the Payload Store card", () => {
  it("shows the used space against 128 GB, amber above 80% and red above 95%", () => {
    const store = (fill: number | null) =>
      storeView({
        used_mb: fill === null ? null : 3_225,
        fill_pct: fill,
        files: fill === null ? null : 40,
        received_at: null,
      });

    expect(store(2.52)).toEqual({
      used: "3.2 GB of 128 GB",
      fraction: 0.0252,
      tone: "",
      files: "40",
    });
    expect([store(85).tone, store(97).tone]).toEqual(["warning", "alarm"]);
    expect(store(null)).toEqual({ used: null, fraction: null, tone: "", files: null });
  });
});
