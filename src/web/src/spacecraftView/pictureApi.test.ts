import { describe, expect, it } from "vitest";

import { joinStretches, type Moment, momentAt, parsePicture, pictureUrl } from "./pictureApi";
import { angleDeg, between, type Quaternion, toInertial, turnDeg } from "./rotation";

const moment = (utc: string, longitude: number, x: number) => ({
  utc,
  position_km: [x, 0, 6880],
  velocity_km_per_s: [7.6, 0, 0],
  sun_direction: [0, 1, 0],
  in_eclipse: false,
  earth_rotation_deg: 359.99,
  latitude_deg: 42,
  longitude_deg: longitude,
  attitudes: {
    sun: [1, 0, 0, 0],
    nadir: [Math.SQRT1_2, Math.SQRT1_2, 0, 0],
    nadir_along_track: [1, 0, 0, 0],
    target: null,
  },
});

const ANSWER = {
  kind: "picture",
  age_hours: 21.5,
  staleness: "nominal",
  shape: {
    model: "6U",
    size_mm: [100, 226.3, 340.5],
    wing_width_mm: 226.3,
    wing_length_mm: 340.5,
    solar_generation_w: 38.4,
    has_imager: true,
  },
  moments: [moment("2026-12-21T09:44:00Z", 179.9, 0), moment("2026-12-21T09:44:05Z", -179.9, 38)],
};

describe("Flight Dynamics' picture", () => {
  it("is asked for the next minute at the clock's speed, an hour at most", () => {
    const at = { flightDynamics: "/api/fd/69024" };

    expect(pictureUrl(at, 1)).toBe("/api/fd/69024/picture?ahead_s=60");
    expect(pictureUrl(at, 0)).toContain("ahead_s=60");
    expect(pictureUrl(at, 60)).toContain("ahead_s=3600");
    expect(pictureUrl(at, 1, { latitudeDeg: 42.7, longitudeDeg: -23 })).toBe(
      "/api/fd/69024/picture?ahead_s=60&latitude_deg=42.7&longitude_deg=-23",
    );
  });

  it("is read whole, and refused when a piece is missing", () => {
    const parsed = parsePicture(ANSWER);

    expect(parsed.kind === "picture" && parsed.moments[0].atMs).toBe(
      Date.parse("2026-12-21T09:44:00Z"),
    );
    expect(() => parsePicture({ ...ANSWER, shape: { ...ANSWER.shape, model: "12U" } })).toThrow();
    expect(() =>
      parsePicture({ ...ANSWER, moments: [{ ...ANSWER.moments[0], sun_direction: [0, 1] }] }),
    ).toThrow();
    expect(
      parsePicture({
        kind: "no_orbit_data",
        shape: ANSWER.shape,
        sun_direction: [0, 0, 1],
        next_fetch_at: "2026-12-21T14:00:00Z",
      }).kind,
    ).toBe("no_orbit_data");
  });

  it("says which place its TARGET is for", () => {
    const place = { latitude_deg: 42.7, longitude_deg: 23.32 };

    expect(parsePicture({ ...ANSWER, place })).toHaveProperty("place", {
      latitudeDeg: 42.7,
      longitudeDeg: 23.32,
    });
    expect(parsePicture({ ...ANSWER, place: null })).toHaveProperty("place", null);
  });

  it("steps between two moments, the short way over the date line, and holds at the end", () => {
    const parsed = parsePicture(ANSWER);
    if (parsed.kind !== "picture") throw new Error("not a picture");
    const [first] = parsed.moments;

    const half = momentAt(parsed.moments, first.atMs + 2500);
    const over = momentAt(parsed.moments, first.atMs + 9000);

    expect(half.held).toBe(false);
    expect(half.moment.positionKm[0]).toBeCloseTo(19);
    expect(Math.abs(half.moment.longitudeDeg)).toBeCloseTo(180);
    expect(over.held).toBe(true);
    expect(over.moment.positionKm[0]).toBe(38);
    expect(momentAt(parsed.moments, first.atMs - 1000).moment.positionKm[0]).toBe(0);
  });
});

describe("one stretch after another", () => {
  const stretch = (
    fromS: number,
    toS: number,
    place: { latitudeDeg: number; longitudeDeg: number } | null = null,
  ) => ({
    place,
    moments: Array.from({ length: (toS - fromS) / 5 + 1 }, (_, index) => {
      return { atMs: (fromS + index * 5) * 1000 } as Moment;
    }),
  });
  const times = (joined: { moments: readonly Moment[] }) =>
    joined.moments.map((m) => m.atMs / 1000);

  it("keeps what was just before the new one", () => {
    expect(times(joinStretches(stretch(0, 60), stretch(20, 80)))).toEqual(times(stretch(0, 80)));
    expect(times(joinStretches(null, stretch(20, 80)))).toEqual(times(stretch(20, 80)));
    expect(joinStretches(stretch(0, 600), stretch(590, 650)).moments).toHaveLength(30 + 13);
  });

  it("starts afresh when the clock jumped, or for another place", () => {
    const sofia = { latitudeDeg: 42.7, longitudeDeg: 23.32 };

    expect(times(joinStretches(stretch(0, 60), stretch(9000, 9060)))).toEqual(
      times(stretch(9000, 9060)),
    );
    expect(times(joinStretches(stretch(500, 560), stretch(0, 60)))).toEqual(times(stretch(0, 60)));
    expect(times(joinStretches(stretch(0, 60), stretch(20, 80, sofia)))).toEqual(
      times(stretch(20, 80)),
    );
  });
});

describe("rotations", () => {
  const quarterAboutX: Quaternion = [Math.SQRT1_2, Math.SQRT1_2, 0, 0];

  it("turn a body direction into TEME as Housekeeping's quaternion means it", () => {
    // A quarter turn about X takes +Y to +Z.
    toInertial(quarterAboutX, [0, 1, 0]).forEach((component, index) =>
      expect(component).toBeCloseTo([0, 0, 1][index]),
    );
  });

  it("measure a turn the short way, whichever sign the quaternion has", () => {
    const flipped = quarterAboutX.map((component) => -component) as unknown as Quaternion;

    expect(turnDeg([1, 0, 0, 0], quarterAboutX)).toBeCloseTo(90);
    expect(turnDeg([1, 0, 0, 0], flipped)).toBeCloseTo(90);
    expect(turnDeg(quarterAboutX, flipped)).toBeCloseTo(0);
    expect(angleDeg([1, 0, 0], [-1, 0, 0])).toBeCloseTo(180);
  });

  it("go between two attitudes at a steady rate", () => {
    const flipped = quarterAboutX.map((component) => -component) as unknown as Quaternion;

    expect(turnDeg([1, 0, 0, 0], between([1, 0, 0, 0], flipped, 1 / 3))).toBeCloseTo(30);
    expect(between(quarterAboutX, quarterAboutX, 0.4)).toEqual(
      quarterAboutX.map((component) => expect.closeTo(component)),
    );
  });
});
