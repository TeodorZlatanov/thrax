import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import type { ImagerView } from "../spacecraftView/imagerView";
import { GroundSource, ImagerWords } from "./ImagerWords";

afterEach(cleanup);

function show(imager: ImagerView) {
  const openCommanding = vi.fn();
  render(<ImagerWords imager={imager} halfSwathShare={0.036} onOpenCommanding={openCommanding} />);
  return openCommanding;
}

it("gives the ground's place and scene, with the warning when there is one", () => {
  show({ kind: "ground", place: "42.70° N 23.32° E", scene: "Swath 19.4 km", warning: "Night." });

  expect(screen.getByText("42.70° N 23.32° E")).toBeTruthy();
  expect(screen.getByText("Swath 19.4 km")).toBeTruthy();
  expect(screen.getByText("Night.")).toBeTruthy();
});

it("leads from space to the Command that turns the imager to the Earth", () => {
  const openCommanding = show({ kind: "space", toGoDeg: null, needsCommand: true });

  fireEvent.click(screen.getByRole("button", { name: "Open Commanding" }));

  expect(openCommanding).toHaveBeenCalledOnce();
});

it("asks for nothing while the spacecraft already turns to the Earth", () => {
  show({ kind: "space", toGoDeg: 48.2, needsCommand: false });

  expect(screen.getByText("Turning to the Earth, 48° to go")).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
});

it("adds nothing while a turn to the Earth has stalled, which the sentence says", () => {
  show({ kind: "space", toGoDeg: null, needsCommand: false });

  expect(screen.getByText("The imager is looking at space")).toBeTruthy();
  expect(screen.queryByText(/Turning|Send/)).toBeNull();
});

it.each([
  ["shown", null],
  ["no-nasa", "No ground picture here: NASA GIBS isn't answering."],
  ["no-ops", "No ground picture here: Thrax isn't answering. Retrying."],
] as const)("always says whose pictures they are, and thanks NASA: %s", (ground, missing) => {
  render(<GroundSource ground={ground} />);

  expect(screen.getByText(/NASA GIBS, Blue Marble. Not what the imager sees now/)).toBeTruthy();
  expect(screen.getByText(/We acknowledge the use of imagery/)).toBeTruthy();
  expect(screen.queryByRole("status")?.textContent ?? null).toBe(missing);
});
