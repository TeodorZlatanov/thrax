import type { SpacecraftPicture } from "../spacecraftView/decidePicture";

/** The most a dial's arc shows; faster than this the number still says it. */
const FULL_RATE_DEG_S = 5;

/** One of the three dials, ready to draw. */
export type Dial = {
  name: string;
  value: string;
  unit: string;
  /** How much of its arc is filled, 0 to 1. */
  fill: number;
  /** Worked out on the ground, so it is greyed. */
  expected: boolean;
};

const NO_DATA = { value: "–", unit: "no data", fill: 0 };

/** The Sun's angle, the body rate and the power, from the picture so they can't disagree with it. */
export function dialsOf(
  { spacecraft, sunAngleDeg, inEclipse, rateDegS, generatedW }: SpacecraftPicture,
  fullOutputW: number | null,
): Dial[] {
  const expected = spacecraft.kind !== "measured";
  const pointed = spacecraft.kind === "measured" || spacecraft.kind === "expected";
  const filled = (value: number, full: number) => Math.min(1, Math.max(0, value / full));
  let sunAngle = NO_DATA;
  if (pointed && inEclipse) sunAngle = { value: "–", unit: "eclipse", fill: 0 };
  else if (pointed && sunAngleDeg !== null) {
    sunAngle = {
      value: sunAngleDeg.toFixed(0),
      unit: "degrees",
      fill: filled(sunAngleDeg, 180),
    };
  }
  return [
    { name: "Sun angle", ...sunAngle, expected },
    {
      name: "Body rate",
      ...(rateDegS === null
        ? NO_DATA
        : {
            value: rateDegS.toFixed(rateDegS < 1 ? 2 : 1),
            unit: "°/s",
            fill: filled(rateDegS, FULL_RATE_DEG_S),
          }),
      expected,
    },
    {
      name: "Generated",
      ...(generatedW === null
        ? NO_DATA
        : {
            value: generatedW.toFixed(0),
            unit: "watts",
            fill: fullOutputW === null ? 0 : filled(generatedW, fullOutputW),
          }),
      expected,
    },
  ];
}
