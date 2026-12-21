import { describe, expect, it } from "vitest";

import type { SpacecraftPicture } from "./decidePicture";
import { groundSeen, halfSwathShare, imagerView } from "./imagerView";
import type { Moment } from "./pictureApi";
import { IMAGER_AXIS, type Quaternion, toInertial, type Vec3 } from "./rotation";

const SUN: Vec3 = [-0.8232807, -0.520811, -0.2257537];

/** One moment of BALKAN-2's recorded orbit, with only what the imager needs. */
function moment(positionKm: Vec3, earthRotationDeg: number, sunDirection: Vec3 = SUN): Moment {
  return { positionKm, earthRotationDeg, sunDirection } as Moment;
}

function picture(
  attitude: Quaternion,
  mode: SpacecraftPicture["mode"],
  kind: "measured" | "expected" | "unknown" = "measured",
  toGoDeg: number | null = null,
) {
  return { spacecraft: { kind, attitude }, mode, toGoDeg };
}

// Worked out in Python by thrax.astro.ground_point and the Sun's height there.
const FAR_SOUTH = moment([-174.4202, -973.3643, -6815.3849], 39.363284);
const SOUTH_NADIR: Quaternion = [0.06782924, 0.86624331, -0.49440992, 0.02409483];
const SOUTH_SUN: Quaternion = [0.48663165, -0.13860611, -0.05276498, 0.86092616];
const PACIFIC = moment(
  [-6531.4535, -2029.0154, -786.4652],
  44.627658,
  [-0.8231365, -0.5210029, -0.2258369],
);
const PACIFIC_TARGET: Quaternion = [0.10208589, -0.84543656, 0.19681754, 0.48587894];
const ATLANTIC_NIGHT = moment(
  [4417.8545, 1964.257, 4889.8977],
  53.902984,
  [-0.8228823, -0.5213408, -0.2259834],
);
const NIGHT_NADIR: Quaternion = [0.39766913, 0.24716644, 0.28872067, 0.83510981];

describe("the ground a line of sight meets", () => {
  it.each([
    [
      "near the pole, straight below",
      FAR_SOUTH,
      SOUTH_NADIR,
      [-81.7989, -139.5225, 529.559, 18.499],
    ],
    ["off to a place 570 km away", PACIFIC, PACIFIC_TARGET, [-3.6003, 156.6299, 766.518, 75.54]],
    ["at 45°, by night", ATLANTIC_NIGHT, NIGHT_NADIR, [45.5167, -29.9322, 509.246, -56.773]],
  ] as const)("agrees with thrax.astro %s", (_, from, attitude, expected) => {
    const seen = groundSeen(from, toInertial(attitude, IMAGER_AXIS))!;

    expect(seen.latitudeDeg).toBeCloseTo(expected[0], 3);
    expect(seen.longitudeDeg).toBeCloseTo(expected[1], 3);
    expect(seen.rangeKm).toBeCloseTo(expected[2], 1);
    expect(seen.sunElevationDeg).toBeCloseTo(expected[3], 2);
  });

  it("is none past the Earth, and none behind the spacecraft", () => {
    expect(groundSeen(FAR_SOUTH, toInertial(SOUTH_SUN, IMAGER_AXIS))).toBeNull();
    const [x, y, z] = toInertial(SOUTH_NADIR, IMAGER_AXIS);
    expect(groundSeen(FAR_SOUTH, [-x, -y, -z])).toBeNull();
  });
});

describe("what the Imager camera says", () => {
  it("gives the place, the swath, the metres a pixel and the distance", () => {
    expect(imagerView(picture(PACIFIC_TARGET, "TARGET"), PACIFIC, "6U")).toEqual({
      kind: "ground",
      place: "3.60° S 156.63° E",
      scene: "Swath 29.8 km · 7.3 m a pixel · 767 km away",
      warning: null,
    });
  });

  it("warns by night, and says how low a low Sun is", () => {
    const night = imagerView(picture(NIGHT_NADIR, "NADIR", "expected"), ATLANTIC_NIGHT, "16U");
    expect(night).toHaveProperty("warning", "Night there. An Image would be too dark.");

    const towards = (degrees: number): Moment => {
      const turn = (degrees * Math.PI) / 180;
      return moment([7000, 0, 0], 0, [Math.sin(turn), Math.cos(turn), 0]);
    };
    const down: Quaternion = [Math.SQRT1_2, 0, Math.SQRT1_2, 0];
    const warning = (degrees: number) => imagerView(picture(down, "NADIR"), towards(degrees), "6U");
    expect(warning(4.7)).toHaveProperty(
      "warning",
      "The Sun is 4° up there. An Image would be too dark.",
    );
    expect(warning(9.99)).toHaveProperty(
      "warning",
      "The Sun is 9° up there. An Image would be too dark.",
    );
    expect(warning(10)).toHaveProperty("warning", null);
  });

  it("says it looks at space, and how far a turn to the Earth has to go", () => {
    expect(imagerView(picture(SOUTH_SUN, "SUN"), FAR_SOUTH, "6U")).toEqual({
      kind: "space",
      toGoDeg: null,
      needsCommand: true,
    });
    expect(imagerView(picture(SOUTH_SUN, "NADIR", "measured", 48.2), FAR_SOUTH, "6U")).toEqual({
      kind: "space",
      toGoDeg: 48.2,
      needsCommand: false,
    });
    // Off its mode and no nearer: the sentence says so, and no Command it already has would help.
    expect(imagerView(picture(SOUTH_SUN, "NADIR"), FAR_SOUTH, "6U")).toEqual({
      kind: "space",
      toGoDeg: null,
      needsCommand: false,
    });
  });

  it("claims nothing where the spacecraft points isn't known, or without an orbit", () => {
    const unknown = { kind: "unknown" };

    expect(imagerView(picture(SOUTH_NADIR, "DETUMBLE", "unknown"), FAR_SOUTH, "6U")).toEqual(
      unknown,
    );
    expect(imagerView(picture(SOUTH_NADIR, "NADIR"), null, "6U")).toEqual(unknown);
    expect(
      imagerView({ spacecraft: { kind: "none" }, mode: null, toGoDeg: null }, FAR_SOUTH, "6U"),
    ).toEqual(unknown);
  });
});

it("draws the swath as wide as the imager's own angle", () => {
  // The 6U's 19.42 km at 500 km, in a picture 2 × 500 × tan 15° = 267.9 km high.
  expect(2 * halfSwathShare("6U")).toBeCloseTo(19.42 / 267.95, 4);
});
