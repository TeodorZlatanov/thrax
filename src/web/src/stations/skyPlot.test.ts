import { describe, expect, it } from "vitest";

import {
  SKY_PLOT_CENTRE,
  SKY_PLOT_HORIZON_RADIUS,
  skyPlotPathData,
  skyPlotPoint,
  skyPlotRingRadius,
} from "./skyPlot";

const C = SKY_PLOT_CENTRE;
const R = SKY_PLOT_HORIZON_RADIUS;

function expectPoint(actual: { x: number; y: number }, x: number, y: number) {
  expect(actual.x).toBeCloseTo(x, 9);
  expect(actual.y).toBeCloseTo(y, 9);
}

describe("skyPlotPoint", () => {
  it("puts north on the horizon at the top", () => {
    expectPoint(skyPlotPoint({ azimuth_deg: 0, elevation_deg: 0 }), C, C - R);
  });

  it("puts east on the right, south at the bottom and west on the left", () => {
    expectPoint(skyPlotPoint({ azimuth_deg: 90, elevation_deg: 0 }), C + R, C);
    expectPoint(skyPlotPoint({ azimuth_deg: 180, elevation_deg: 0 }), C, C + R);
    expectPoint(skyPlotPoint({ azimuth_deg: 270, elevation_deg: 0 }), C - R, C);
  });

  it("puts the zenith at the centre, whatever the azimuth", () => {
    expectPoint(skyPlotPoint({ azimuth_deg: 0, elevation_deg: 90 }), C, C);
    expectPoint(skyPlotPoint({ azimuth_deg: 217, elevation_deg: 90 }), C, C);
  });

  it("is linear in elevation: 45° is halfway out, 30° two thirds", () => {
    expectPoint(skyPlotPoint({ azimuth_deg: 90, elevation_deg: 45 }), C + R / 2, C);
    expectPoint(skyPlotPoint({ azimuth_deg: 180, elevation_deg: 30 }), C, C + (2 * R) / 3);
  });

  it("goes clockwise: north-east is up and to the right", () => {
    const { x, y } = skyPlotPoint({ azimuth_deg: 45, elevation_deg: 0 });
    expectPoint({ x, y }, C + R * Math.SQRT1_2, C - R * Math.SQRT1_2);
  });

  it("holds an elevation below the horizon to the edge", () => {
    expectPoint(skyPlotPoint({ azimuth_deg: 90, elevation_deg: -2 }), C + R, C);
  });
});

describe("skyPlotRingRadius", () => {
  it("puts the 30° and 60° rings at two thirds and one third of the horizon", () => {
    expect(skyPlotRingRadius(30)).toBeCloseTo(28, 9);
    expect(skyPlotRingRadius(60)).toBeCloseTo(14, 9);
  });
});

describe("skyPlotPathData", () => {
  it("moves to the first direction and draws lines to the rest", () => {
    const path = skyPlotPathData([
      { azimuth_deg: 0, elevation_deg: 0 },
      { azimuth_deg: 0, elevation_deg: 90 },
      { azimuth_deg: 90, elevation_deg: 0 },
    ]);
    expect(path).toBe("M50.00 8.00L50.00 50.00L92.00 50.00");
  });

  it("is empty for no directions", () => {
    expect(skyPlotPathData([])).toBe("");
  });
});
