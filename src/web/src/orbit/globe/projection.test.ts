import { describe, expect, it } from "vitest";

import { type GlobeView, projectAboveEarth } from "./projection";

const view: GlobeView = {
  centreX: 500,
  centreY: 400,
  radius: 300,
  centreLongitude: 23,
  centreLatitude: 42,
};

describe("projectAboveEarth", () => {
  it("puts the point facing the viewer at the centre of the globe", () => {
    expect(projectAboveEarth(23, 42, 1, view)).toEqual({
      x: 500,
      y: 400,
      visible: true,
      facing: 1,
    });
  });

  it("hides a point on the far side of the Earth", () => {
    expect(projectAboveEarth(-157, -42, 1.08, view).visible).toBe(false);
  });

  it("keeps a spacecraft just past the limb visible, because it flies above the Earth", () => {
    // 92° from the centre point: behind the limb on the surface, but 8% above it is in view.
    expect(projectAboveEarth(23 + 92, 0, 1, { ...view, centreLatitude: 0 }).visible).toBe(false);
    expect(projectAboveEarth(23 + 92, 0, 1.08, { ...view, centreLatitude: 0 }).visible).toBe(true);
  });

  it("puts a point 90° east on the right-hand limb", () => {
    const point = projectAboveEarth(23 + 90, 0, 1, { ...view, centreLatitude: 0 });
    expect(point.x).toBeCloseTo(800);
    expect(point.y).toBeCloseTo(400);
  });
});
