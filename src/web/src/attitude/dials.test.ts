import { describe, expect, it } from "vitest";

import type { SpacecraftPicture } from "../spacecraftView/decidePicture";
import { dialsOf } from "./dials";

const MEASURED = {
  spacecraft: { kind: "measured", attitude: [1, 0, 0, 0] },
  inEclipse: false,
  sunAngleDeg: 45.4,
  rateDegS: 0.52,
  generatedW: 27.1,
} as unknown as SpacecraftPicture;
const EXPECTED = {
  ...MEASURED,
  spacecraft: { kind: "expected", attitude: [1, 0, 0, 0] },
  rateDegS: null,
} as SpacecraftPicture;

const shown = (picture: SpacecraftPicture) =>
  dialsOf(picture, 38.4).map(({ value, unit }) => `${value} ${unit}`);

describe("the three dials", () => {
  it("shows what the packet said, each on its own scale", () => {
    expect(dialsOf(MEASURED, 54.2)).toEqual([
      { name: "Sun angle", value: "45", unit: "degrees", fill: 45.4 / 180, expected: false },
      { name: "Body rate", value: "0.52", unit: "°/s", fill: 0.52 / 5, expected: false },
      { name: "Generated", value: "27", unit: "watts", fill: 0.5, expected: false },
    ]);
  });

  it("greys what is expected between Passes, and claims no body rate", () => {
    expect(shown(EXPECTED)).toEqual(["45 degrees", "– no data", "27 watts"]);
    expect(dialsOf(EXPECTED, 38.4).every((dial) => dial.expected)).toBe(true);
  });

  it("reads eclipse for the Sun, and no power", () => {
    const dark = { ...EXPECTED, inEclipse: true, sunAngleDeg: null, generatedW: 0 };

    expect(shown(dark)).toEqual(["– eclipse", "– no data", "0 watts"]);
  });

  it("says no data where the spacecraft points isn't known", () => {
    const lost = {
      ...EXPECTED,
      spacecraft: { kind: "unknown", attitude: [1, 0, 0, 0] },
      generatedW: null,
    } as SpacecraftPicture;

    expect(shown(lost)).toEqual(["– no data", "– no data", "– no data"]);
  });

  it("stops at a full arc for a fast tumble, and still says how fast", () => {
    const rate = dialsOf({ ...MEASURED, rateDegS: 8.25 }, 38.4)[1];

    expect(rate).toMatchObject({ value: "8.3", fill: 1 });
  });
});
