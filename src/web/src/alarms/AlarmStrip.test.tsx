import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { BALKAN_2 } from "../mission/fleetApi";
import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { AlarmStrip } from "./AlarmStrip";
import type { ActiveAlarms, MissionAlarm } from "./useAlarms";

beforeEach(() => localStorage.clear());
afterEach(cleanup);

const SAFE: MissionAlarm = {
  mission: LIVE_ADDRESSES.mission,
  processor: "realtime",
  kind: "parameter",
  name: "/BALKAN2/OBC_MODE",
  seqNum: 10,
  level: "ALARM",
  triggeredAt: "2026-10-30T13:37:16.001Z",
  receivedAt: "2026-10-30T13:37:16.428Z",
  value: "SAFE",
  limit: null,
  outOfLimits: true,
  acknowledged: false,
  shelvedUntil: null,
};

const active = (alarms: MissionAlarm[]): ActiveAlarms => ({
  alarms,
  lost: false,
  unread: new Set(),
  unheard: new Set(),
  missions: [LIVE_ADDRESSES],
});

it("names the newest alarm, its spacecraft and how many more wait", () => {
  const older = { ...SAFE, seqNum: 9, receivedAt: "2026-10-30T12:00:00Z" };
  render(<AlarmStrip active={active([older, SAFE])} onOpen={vi.fn()} />);

  expect(screen.getByText("OBC_MODE")).toBeTruthy();
  expect(screen.getByText(BALKAN_2.name)).toBeTruthy();
  expect(screen.getByText("+1 more")).toBeTruthy();
});

it("takes no room when no alarm waits", () => {
  const { container } = render(
    <AlarmStrip active={active([{ ...SAFE, acknowledged: true }])} onOpen={vi.fn()} />,
  );

  expect(container.childElementCount).toBe(0);
});

it("stays closed until a newer alarm, on the next screen too", () => {
  const first = render(<AlarmStrip active={active([SAFE])} onOpen={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Close the alarm notice" }));
  expect(screen.queryByText("OBC_MODE")).toBeNull();
  first.unmount();

  const newer = { ...SAFE, seqNum: 11, receivedAt: "2026-10-30T14:00:00Z" };
  const { rerender } = render(<AlarmStrip active={active([SAFE])} onOpen={vi.fn()} />);
  expect(screen.queryByText("OBC_MODE")).toBeNull();
  rerender(<AlarmStrip active={active([SAFE, newer])} onOpen={vi.fn()} />);
  expect(screen.getByText("OBC_MODE")).toBeTruthy();
});

it("opens the comment field in place of its actions, and gives them back on Cancel", () => {
  render(<AlarmStrip active={active([SAFE])} onOpen={vi.fn()} />);

  fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Comment, optional"));
  expect(screen.queryByRole("link", { name: "Open Alarms" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("link", { name: "Open Alarms" })).toBeTruthy();
});
