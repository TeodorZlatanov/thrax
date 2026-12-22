import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import type { PassesAnswer, PassSummary } from "./passesApi";
import { passIllumination } from "./passIllumination";
import { PassPanel } from "./PassPanel";

vi.mock("./passIllumination", async (original) => {
  const actual = await original<typeof import("./passIllumination")>();
  return { ...actual, passIllumination: vi.fn(actual.passIllumination) };
});

afterEach(cleanup);

const START_MS = Date.parse("2026-12-19T12:00:00Z");
const at = (minutes: number) => new Date(START_MS + minutes * 60_000).toISOString();
const pass = (index: number): PassSummary =>
  ({
    id: `plana-${index}`,
    station_id: "plana",
    aos: at(index * 60),
    los: at(index * 60 + 10),
    duration_s: 600,
    max_elevation_deg: 40,
    max_elevation_utc: at(index * 60 + 5),
    aos_azimuth_deg: 10,
    aos_compass: "N",
    los_azimuth_deg: 190,
    los_compass: "S",
    sunlit_at_aos: true,
    illumination_changes: [],
  }) as unknown as PassSummary;
// Every poll's answer is a new object, as JSON gives it.
const answer = () =>
  ({
    kind: "passes",
    passes: Array.from({ length: 50 }, (_, index) => pass(index)),
    after_24_hours: [],
  }) as unknown as PassesAnswer;

const onSelect = vi.fn();
const nothing = () => {};
const onPreview = vi.fn();
const onBackToLive = vi.fn();
const panel = (nowMs: number, opened: number | null = null, previewing = false) => (
  <PassPanel
    answer={answer()}
    stale={false}
    nowMs={nowMs}
    stations={[]}
    greying={{ emulatorLost: false }}
    lookAngles={null}
    lookAnglesStale={false}
    selectedPass={
      opened === null ? null : { noradId: LIVE_ADDRESSES.spacecraft.noradId, id: `plana-${opened}` }
    }
    onSelectPass={onSelect}
    previewing={previewing}
    onPreview={onPreview}
    onBackToLive={onBackToLive}
    spacecraft={LIVE_ADDRESSES.spacecraft}
    others={[]}
    conflicts={[]}
    onOpenConflict={nothing}
  />
);

it("draws again only the rows a second changes, so a full fleet's list never stalls the globe", () => {
  const { rerender } = render(panel(START_MS + 60_000));
  vi.mocked(passIllumination).mockClear();

  rerender(panel(START_MS + 61_000));

  // The Pass in progress: its card and its row.
  expect(passIllumination).toHaveBeenCalledTimes(2);
});

it("still moves a Pass in progress on, and opens a row", () => {
  const { rerender, container } = render(panel(START_MS + 60_000));
  const width = () =>
    container.querySelector<HTMLElement>(".pass-row .pass-progress i")?.style.width;
  expect(width()).toBe("10%");

  rerender(panel(START_MS + 5 * 60_000));
  expect(width()).toBe("50%");
  fireEvent.click(screen.getAllByRole("button", { name: /plana/ })[1]);

  expect(onSelect).toHaveBeenCalledWith({
    noradId: LIVE_ADDRESSES.spacecraft.noradId,
    id: "plana-1",
  });
});

it("shows the opened pass on the globe at its highest point, and goes back to live", () => {
  const { rerender } = render(panel(START_MS, 1));
  fireEvent.click(screen.getByRole("button", { name: "Show on globe" }));
  expect(onPreview).toHaveBeenCalledWith(at(65));

  rerender(panel(START_MS, 1, true));
  fireEvent.click(screen.getByRole("button", { name: "Back to live" }));
  expect(onBackToLive).toHaveBeenCalledOnce();
});

it("offers no preview of a highest point that is past or over 24 hours ahead", () => {
  const { rerender } = render(panel(START_MS + 6 * 60_000, 0));
  expect(screen.queryByRole("button", { name: "Show on globe" })).toBeNull();

  rerender(panel(START_MS, 30));
  expect(screen.queryByRole("button", { name: "Show on globe" })).toBeNull();
});
