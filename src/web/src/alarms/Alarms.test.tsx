import { cleanup, render, screen as page } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import { NamesContext } from "../names/useNames";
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

let changes: unknown[] = [];

/** How often S9's history was read, whatever else was asked for. */
const historyReads = () =>
  vi.mocked(fetch).mock.calls.filter(([url]) => String(url).includes("/archive/")).length;

beforeEach(() => {
  changes = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => Response.json(url.includes("yamcs-changes") ? changes : {})),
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
  expect(historyReads()).toBe(1);

  rerender(
    screen({
      alarms: OPEN.map((alarm) => ({ ...alarm, acknowledged: true })),
      ...heard,
    }),
  );
  expect(historyReads()).toBe(1);

  rerender(screen({ alarms: OPEN.slice(1), ...heard }));
  expect(historyReads()).toBe(2);

  rerender(screen({ alarms: OPEN.slice(1), ...heard, lost: true, unheard: new Set(["live"]) }));
  vi.mocked(fetch).mockClear();
  rerender(screen({ alarms: OPEN.slice(1), ...heard }));
  expect(historyReads()).toBe(1);
});

it("names who acknowledged an alarm", async () => {
  const [alarm] = OPEN;
  changes = [
    {
      mission: "live",
      action: "acknowledge",
      command_id: null,
      alarm_name: alarm.name,
      alarm_seq_num: alarm.seqNum,
      at: alarm.triggeredAt,
      by: { account: "1", role: "operator" },
    },
  ];
  const known = new Map([["1", "Mira"]]);
  render(
    <NamesContext value={{ known, erased: new Set(), askFor: () => {} }}>
      {screen({ alarms: [{ ...alarm, acknowledged: true, shelvedUntil: null }], ...heard })}
    </NamesContext>,
  );

  await page.findByText("Mira");
});
