import { describe, expect, it } from "vitest";

import { type CountryLabelCandidate, boxesOverlap, chooseCountryLabels } from "./countryLabels";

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
  it("keeps every name when none overlap", () => {
    const labels = chooseCountryLabels(
      [candidate("Bulgaria", 0, 0, 0.003), candidate("Romania", 100, 0, 0.006)],
      [],
    );

    expect(names(labels)).toEqual(["Romania", "Bulgaria"]);
  });

  it("leaves out the smaller country's name where two overlap", () => {
    const labels = chooseCountryLabels(
      [candidate("North Macedonia", 10, 4, 0.0006), candidate("Greece", 0, 0, 0.003)],
      [],
    );

    expect(names(labels)).toEqual(["Greece"]);
  });

  it("leaves out a name that would cover a station or the spacecraft tag", () => {
    const labels = chooseCountryLabels(
      [candidate("Russia", 0, 0, 0.4), candidate("Bulgaria", 100, 0, 0.003)],
      [{ left: 30, top: 8, right: 90, bottom: 20 }],
    );

    expect(names(labels)).toEqual(["Bulgaria"]);
  });

  it("lets a name dropped for an overlap free its place for no one else", () => {
    // Serbia loses to Romania, so it can't then block Bosnia, which only overlaps Serbia.
    const labels = chooseCountryLabels(
      [
        candidate("Romania", 0, 0, 0.006),
        candidate("Serbia", 30, 0, 0.002),
        candidate("Bosnia and Herz.", 60, 0, 0.001),
      ],
      [],
    );

    expect(names(labels)).toEqual(["Romania", "Bosnia and Herz."]);
  });

  it("chooses the same names whatever order the candidates come in", () => {
    const candidates = [
      candidate("A", 0, 0, 3),
      candidate("B", 20, 0, 2),
      candidate("C", 50, 0, 1),
      candidate("D", 70, 4, 4),
    ];

    expect(names(chooseCountryLabels(candidates, []))).toEqual(
      names(chooseCountryLabels([...candidates].reverse(), [])),
    );
  });
});
