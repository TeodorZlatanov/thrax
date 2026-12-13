import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Alarms } from "./Alarms";
import { parseAlarms } from "./alarmsApi";
import { RECORDED_ALARMS } from "./recordedAlarms";
import type { ActiveAlarms } from "./useAlarms";

const OPEN = parseAlarms(RECORDED_ALARMS, "realtime");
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
  const { rerender } = render(screen({ alarms: OPEN, lost: false }));
  expect(fetch).toHaveBeenCalledTimes(1);

  rerender(
    screen({ alarms: OPEN.map((alarm) => ({ ...alarm, acknowledged: true })), lost: false }),
  );
  expect(fetch).toHaveBeenCalledTimes(1);

  rerender(screen({ alarms: OPEN.slice(1), lost: false }));
  expect(fetch).toHaveBeenCalledTimes(2);

  rerender(screen({ alarms: OPEN.slice(1), lost: true }));
  vi.mocked(fetch).mockClear();
  rerender(screen({ alarms: OPEN.slice(1), lost: false }));
  expect(fetch).toHaveBeenCalledTimes(1);
});
