import { describe, expect, it } from "vitest";

import { periodS, pointUnder, simulatedScene, TIMES_REAL_SPEED } from "./simulatedOrbits";

describe("a made-up orbit", () => {
  it("takes as long as a real one at its height", () => {
    // 500 km: a = 6878.137 km, so 2 pi sqrt(a^3 / 398600.4418) = 5676.98 s, or 94.6 min.
    expect(periodS(500)).toBeCloseTo(5676.98, 1);
  });

  it("crosses the equator at its node and reaches its tilt a quarter turn on", () => {
    const orbit = { inclinationDeg: 52, nodeDeg: -40 };

    expect(pointUnder(orbit, 0).latitudeDeg).toBeCloseTo(0);
    expect(pointUnder(orbit, 0).longitudeDeg).toBeCloseTo(-40);
    expect(pointUnder(orbit, 90).latitudeDeg).toBeCloseTo(52);
    expect(pointUnder(orbit, 90).longitudeDeg).toBeCloseTo(50);
  });
});

describe("simulatedScene", () => {
  it("names no spacecraft, and shows nothing of the mission", () => {
    const { scene } = simulatedScene(12);

    expect([scene.spacecraft, ...scene.others.map((each) => each.spacecraft)]).toHaveLength(4);
    for (const each of [scene.spacecraft, ...scene.others.map((other) => other.spacecraft)]) {
      expect(each?.name).toBeNull();
    }
    expect(scene.stations).toEqual([]);
  });

  it("holds each orbit still for the viewer while the Earth turns", () => {
    const opened = simulatedScene(0);
    const later = simulatedScene(60);
    const fromFacing = ({ facing, scene }: typeof opened) =>
      (scene.ring?.points[45].longitudeDeg ?? 0) - facing.longitudeDeg;

    expect(fromFacing(later)).toBeCloseTo(fromFacing(opened));
    // 60 s on the page is 40 min of flight: the Earth turns 360 x 2400 / 86164 = 10.03 degrees.
    expect(opened.facing.longitudeDeg - later.facing.longitudeDeg).toBeCloseTo(10.03, 2);
  });

  it("starts the trail at the spacecraft, wherever it has got to", () => {
    for (const elapsedS of [0, 37, periodS(500) / TIMES_REAL_SPEED + 5, 4000]) {
      const { scene } = simulatedScene(elapsedS);
      const { points, trailStart } = scene.ring!;
      const behind = points[trailStart].latitudeDeg;
      const ahead = points[trailStart + 1].latitudeDeg;
      const here = scene.spacecraft!.latitudeDeg;

      expect(here).toBeGreaterThanOrEqual(Math.min(behind, ahead) - 0.05);
      expect(here).toBeLessThanOrEqual(Math.max(behind, ahead) + 0.05);
    }
  });
});
