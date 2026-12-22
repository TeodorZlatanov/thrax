import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { UnbrokenDates } from "./UnbrokenDates";

afterEach(cleanup);

const whole = (text: string) => {
  const { container } = render(<UnbrokenDates text={text} />);
  expect(container.textContent).toBe(text);
  return [...container.querySelectorAll(".unbroken")].map((each) => each.textContent);
};

describe("UnbrokenDates", () => {
  it("keeps each date whole and every other word as it was", () => {
    expect(whole("from=2026-12-22 05:02:03 to=2026-12-22 08:48:35")).toEqual([
      "2026-12-22",
      "2026-12-22",
    ]);
  });

  it("keeps a date with its time whole", () => {
    expect(whole("DUMP 2026-10-31T06:54:00Z · COMPLETED")).toEqual(["2026-10-31T06:54:00Z"]);
  });

  it("leaves text without a date alone", () => {
    expect(whole("mode=NADIR")).toEqual([]);
  });
});
