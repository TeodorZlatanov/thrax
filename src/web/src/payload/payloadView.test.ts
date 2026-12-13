import { describe, expect, it } from "vitest";

import { parseFileDownlinks, parseImages } from "./payloadApi";
import {
  capturedText,
  deleteConfirmation,
  downlinking,
  downlinkRows,
  fillPercent,
  footprintText,
  catalogued,
  imagesToday,
  sizeText,
  cloudCoverText,
  qualityChips,
  stateChip,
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
    expect(footprintText(image)).toBe("42.70°\u00a0N 23.32°\u00a0E");
    expect(footprintText(southWest)).toBe("33.90°\u00a0S 70.60°\u00a0W");
    expect(footprintText(offEarth)).toBe("Off the Earth");
    expect([stateChip(image, new Set()).text, stateChip(offEarth, new Set()).text]).toEqual([
      "Onboard",
      "Deleted",
    ]);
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
        file_list_at: null,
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

describe("deleting Images", () => {
  const never = { file_name: "IMG-000001-PAN", state: "onboard" } as const;
  const down = { file_name: "IMG-000002-ALL", state: "downlinked" } as const;

  it("asks for an Image's file name, typed, only when it never came down", () => {
    expect(deleteConfirmation([never])).toEqual({
      title: "Delete an Image never downlinked?",
      body: "IMG-000001-PAN was never downlinked. It will be lost.",
      confirm: "Delete Image",
      typed: "IMG-000001-PAN",
    });
    expect(deleteConfirmation([down])).toMatchObject({
      title: "Delete IMG-000002-ALL?",
      typed: null,
    });
  });

  it("asks for the count, typed, for several when any would be lost", () => {
    expect(deleteConfirmation([never, down])).toMatchObject({
      confirm: "Delete 2 Images",
      body: "1 of them came down; IMG-000001-PAN will be lost.",
      typed: "DELETE 2 IMAGES",
    });
    expect(deleteConfirmation([down, down]).typed).toBeNull();
  });

  it("takes an Image the catalogue doesn't know as never downlinked", () => {
    const images = parseImages([IMAGE]);

    expect([catalogued(images, 1).file_name, catalogued(images, 42)]).toEqual([
      "IMG-000001-PAN",
      { file_name: "IMG-000042", state: "onboard" },
    ]);
  });
});

describe("File Downlinks", () => {
  const downlinks = parseFileDownlinks([
    {
      id: "7",
      file_name: "IMG-000002-ALL",
      number: 2,
      state: "paused",
      bytes_received: 120_000_000,
      bytes_total: 200_000_000,
      started_at: "2026-10-31T14:10:00Z",
    },
    {
      id: "6",
      file_name: "IMG-000001-PAN",
      number: 1,
      state: "completed",
      bytes_received: 25_000_000,
      bytes_total: 25_000_000,
      started_at: "2026-10-31T14:05:00Z",
    },
  ]);

  it("show each transfer's progress, what is still to come, and its state", () => {
    expect(downlinkRows(downlinks)).toEqual([
      {
        id: "7",
        file: "IMG-000002-ALL",
        fraction: 0.6,
        remaining: "80 MB to come",
        state: "Paused until the next S-band Pass",
      },
      { id: "6", file: "IMG-000001-PAN", fraction: 1, remaining: "25 MB", state: "Completed" },
    ]);
  });

  it("mark an Image downlinking while its transfer goes on, and downlinked once it came", () => {
    const [image] = parseImages([IMAGE]);
    const [arrived] = parseImages([
      { ...IMAGE, state: "downlinked", downlinked_at: "2026-10-31T14:06:00Z" },
    ]);
    const going = downlinking(downlinks);

    expect([...going]).toEqual([2]);
    expect(stateChip({ ...image, number: 2 }, going)).toEqual({
      text: "Downlinking",
      tone: "info",
    });
    expect(stateChip(arrived, going)).toEqual({ text: "Downlinked", tone: "nominal" });
    expect(() => parseFileDownlinks([{ id: "x" }])).toThrow("Not File Downlinks");
  });
});

describe("an Image's quality chips", () => {
  it("are none for an Image with nothing wrong", () => {
    const [image] = parseImages([IMAGE]);

    expect(qualityChips(image)).toEqual([]);
  });

  it("name each flag the ops service set, Blurred first", () => {
    const [image] = parseImages([{ ...IMAGE, blurred: true, beyond_off_nadir_limit: true }]);

    expect(qualityChips(image)).toEqual(["Blurred", "Beyond limit"]);
  });

  it("name all four in order", () => {
    const [image] = parseImages([
      { ...IMAGE, blurred: true, off_target: true, too_dark: true, beyond_off_nadir_limit: true },
    ]);

    expect(qualityChips(image)).toEqual(["Blurred", "Off target", "Too dark", "Beyond limit"]);
  });
});

describe("an Image's cloud cover", () => {
  it("reads as a whole percentage once Open-Meteo has said", () => {
    const [image] = parseImages([{ ...IMAGE, cloud_cover_pct: 34.4 }]);

    expect(cloudCoverText(image)).toBe("34% cloud");
  });

  it("is unknown until then, never an invented number", () => {
    const [image] = parseImages([IMAGE]);

    expect(cloudCoverText(image)).toBe("Cloud cover unknown");
  });

  it("is nothing for an Image of no ground", () => {
    const [image] = parseImages([{ ...IMAGE, latitude_deg: null, longitude_deg: null }]);

    expect(cloudCoverText(image)).toBe("");
  });
});
