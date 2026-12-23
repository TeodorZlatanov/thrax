import { describe, expect, it } from "vitest";

import {
  type CountryLabelCandidate,
  boxesOverlap,
  chooseCountryLabels,
  roomyCountryNames,
} from "./countryLabels";

function candidate(name: string, left: number, top: number, areaSteradians: number) {
  return {
    name,
    x: left + 20,
    y: top + 6,
    box: { left, top, right: left + 40, bottom: top + 12 },
    areaSteradians,
  } satisfies CountryLabelCandidate;
}

const names = (labels: CountryLabelCandidate[]) => labels.map((label) => label.name);

describe("boxesOverlap", () => {
  it("is true for boxes that share area", () => {
    expect(
      boxesOverlap(
        { left: 0, top: 0, right: 10, bottom: 10 },
        { left: 5, top: 5, right: 15, bottom: 15 },
      ),
    ).toBe(true);
  });

  it("is false for boxes that only touch", () => {
    expect(
      boxesOverlap(
        { left: 0, top: 0, right: 10, bottom: 10 },
        { left: 10, top: 0, right: 20, bottom: 10 },
      ),
    ).toBe(false);
  });
});

describe("chooseCountryLabels", () => {
  const placed = (labels: CountryLabelCandidate[]) =>
    labels.map((label) => [label.name, label.x, label.y]);

  it("keeps every name on its label point when none overlap", () => {
    const labels = chooseCountryLabels(
      [candidate("Bulgaria", 0, 0, 0.003), candidate("Romania", 100, 0, 0.006)],
      [],
    );

    expect(placed(labels)).toEqual([
      ["Romania", 120, 6],
      ["Bulgaria", 20, 6],
    ]);
  });

  it("moves the smaller country's name one line below where two overlap", () => {
    const labels = chooseCountryLabels(
      [candidate("North Macedonia", 10, 4, 0.0006), candidate("Greece", 0, 0, 0.003)],
      [],
    );

    expect(placed(labels)).toEqual([
      ["Greece", 20, 6],
      ["North Macedonia", 30, 22],
    ]);
  });

  it("moves a name one line above when its own place and the line below are blocked", () => {
    // Plana's and Plyachka's names cover Bulgaria's label point and the line under it.
    const stationNames = [
      { left: 10, top: 100, right: 70, bottom: 112 },
      { left: 10, top: 112, right: 70, bottom: 124 },
    ];

    const labels = chooseCountryLabels([candidate("Bulgaria", 0, 100, 0.003)], stationNames);

    expect(placed(labels)).toEqual([["Bulgaria", 20, 94]]);
  });

  it("tries a line and a half right, then left, before giving up", () => {
    const leftSide = [{ left: -20, top: 84, right: 15, bottom: 128 }];
    const rightSide = [{ left: 25, top: 84, right: 60, bottom: 128 }];

    const right = chooseCountryLabels([candidate("Bulgaria", 0, 100, 0.003)], leftSide);
    const left = chooseCountryLabels([candidate("Bulgaria", 0, 100, 0.003)], rightSide);

    expect(placed(right)).toEqual([["Bulgaria", 38, 106]]);
    expect(placed(left)).toEqual([["Bulgaria", 2, 106]]);
  });

  it("leaves out a name when every place near its label point is taken", () => {
    const labels = chooseCountryLabels(
      [candidate("Russia", 0, 0, 0.4), candidate("Bulgaria", 100, 0, 0.003)],
      [{ left: -30, top: -20, right: 70, bottom: 32 }],
    );

    expect(names(labels)).toEqual(["Bulgaria"]);
  });

  it("lets a name with no free place block no one else", () => {
    // Serbia finds no place, so it can't then block Bosnia, which would only overlap Serbia.
    const labels = chooseCountryLabels(
      [
        candidate("Romania", 0, 0, 0.006),
        candidate("Serbia", 30, 0, 0.002),
        candidate("Bosnia and Herz.", 60, 0, 0.001),
      ],
      [
        { left: 25, top: -20, right: 60, bottom: 0 },
        { left: 25, top: 12, right: 60, bottom: 32 },
        { left: 48, top: 0, right: 60, bottom: 12 },
      ],
    );

    expect(names(labels)).toEqual(["Romania", "Bosnia and Herz."]);
  });

  it("chooses the same names in the same places whatever order the candidates come in", () => {
    const candidates = [
      candidate("A", 0, 0, 3),
      candidate("B", 20, 0, 2),
      candidate("C", 50, 0, 1),
      candidate("D", 70, 4, 4),
    ];

    expect(placed(chooseCountryLabels(candidates, []))).toEqual(
      placed(chooseCountryLabels([...candidates].reverse(), [])),
    );
  });
});

describe("roomyCountryNames", () => {
  const at = (name: string, longitudeDeg: number, latitudeDeg: number) => ({
    name,
    longitudeDeg,
    latitudeDeg,
  });
  const names = (countries: ReturnType<typeof at>[], radius = 300) =>
    roomyCountryNames(countries, radius, () => 50).map((country) => country.name);

  it("leaves out a smaller country's name with no room beside a larger one's", () => {
    // 10 degrees on a 300 px globe are 52 px; two 50 px names need 80.
    expect(names([at("Large", 0, 0), at("Beside", 10, 0), at("Further", 16, 0)])).toEqual([
      "Large",
      "Further",
    ]);
  });

  it("keeps a name a few lines above or below another", () => {
    // 5 degrees are 26 px, and a line needs 22.
    expect(names([at("Large", 0, 0), at("Above", 0, 5), at("Below", 0, -4)])).toEqual([
      "Large",
      "Above",
    ]);
  });

  it("finds a neighbour across the 180th meridian", () => {
    expect(names([at("West", 178, 0), at("East", -178, 0)])).toEqual(["West"]);
  });

  it("has room for more names on a larger globe", () => {
    const pair = [at("Large", 0, 0), at("Beside", 10, 0)];

    expect(names(pair, 300)).toHaveLength(1);
    expect(names(pair, 600)).toHaveLength(2);
  });
});
