import { describe, expect, it } from "vitest";

import { parseImages } from "./payloadApi";
import { capturedText, footprintText, sizeText, stateText } from "./payloadView";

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

    expect([sizeText(25_000_000), sizeText(200_000_000), sizeText(1_250_000_000)]).toEqual([
      "25 MB",
      "200 MB",
      "1.3 GB",
    ]);
    expect(capturedText(image.captured_at)).toBe("31 Oct 14:02:07 UTC");
    expect(footprintText(image)).toBe("42.70° N 23.32° E");
    expect(footprintText(southWest)).toBe("33.90° S 70.60° W");
    expect(footprintText(offEarth)).toBe("Off the Earth");
    expect([stateText(image), stateText(offEarth)]).toEqual(["Onboard", "Deleted"]);
  });
});
