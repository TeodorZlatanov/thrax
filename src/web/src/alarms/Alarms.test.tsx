import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { Alarms } from "./Alarms";
import { parseAlarms } from "./alarmsApi";
import { RECORDED_ALARMS } from "./recordedAlarms";
import type { ActiveAlarms } from "./useAlarms";

const OPEN = parseAlarms(RECORDED_ALARMS, "realtime").map((alarm) => ({
  ...alarm,
  mission: "live",
}));
const MISSIONS = [LIVE_ADDRESSES];
const heard = {
  lost: false,
  unread: new Set<string>(),
  unheard: new Set<string>(),
  missions: MISSIONS,
};
const NOW_MS = Date.parse("2026-10-30T14:20:42Z");

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json({})),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function screen(active: ActiveAlarms) {
  const nothing = () => {};
  return (
    <Alarms
      active={active}
      passes={null}
      nowMs={NOW_MS}
      onOpenParameter={nothing}
      onOpenAnomaly={nothing}
    />
  );
}

it("reads the history again when an alarm ends and when Yamcs is back, and not otherwise", () => {
  const { rerender } = render(screen({ alarms: OPEN, ...heard }));
  expect(fetch).toHaveBeenCalledTimes(1);

  rerender(
    screen({
      alarms: OPEN.map((alarm) => ({ ...alarm, acknowledged: true })),
      ...heard,
    }),
  );
  expect(fetch).toHaveBeenCalledTimes(1);

  rerender(screen({ alarms: OPEN.slice(1), ...heard }));
  expect(fetch).toHaveBeenCalledTimes(2);

  rerender(screen({ alarms: OPEN.slice(1), ...heard, lost: true, unheard: new Set(["live"]) }));
  vi.mocked(fetch).mockClear();
  rerender(screen({ alarms: OPEN.slice(1), ...heard }));
  expect(fetch).toHaveBeenCalledTimes(1);
});
