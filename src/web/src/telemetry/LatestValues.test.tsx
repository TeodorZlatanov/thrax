import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { LatestValues } from "./Telemetry";

afterEach(cleanup);

it("brings the plotted row into sight where scrolling answers with a promise", () => {
  const scrolled: Element[] = [];
  Element.prototype.scrollIntoView = vi.fn(function (this: Element) {
    scrolled.push(this);
    return Promise.resolve();
  });
  const table = (plotted: string) => (
    <LatestValues view={{ kind: "loading" }} offset={null} plotted={plotted} onPlot={() => {}} />
  );

  const { rerender } = render(table("BAT_SOC"));
  rerender(table("ATT_QZ"));

  const row = screen.getByRole("button", { name: /ATT_QZ/ }).closest("tr");
  expect(scrolled.at(-1)).toBe(row);
});
