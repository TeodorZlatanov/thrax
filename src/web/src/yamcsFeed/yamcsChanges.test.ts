import { expect, it } from "vitest";

import type { MadeBy } from "../names/madeBy";
import { parseYamcsChanges, whoChangedAlarm, whoChangedCommand } from "./yamcsChanges";

const MIRA: MadeBy = { account: "1", role: "operator" };
const IVO: MadeBy = { account: "2", role: "operator" };

const alarm = {
  mission: "live",
  name: "/BALKAN2/BAT_SOC",
  seqNum: 4,
  triggeredAt: "2026-12-23T10:00:00Z",
};

function alarmChange(action: string, at: string, by: MadeBy, mission = "live") {
  return {
    mission,
    action,
    command_id: null,
    alarm_name: alarm.name,
    alarm_seq_num: alarm.seqNum,
    at,
    by,
  };
}

it("finds who last did it to this alarm, and not to an earlier one with its number", () => {
  const changes = parseYamcsChanges([
    alarmChange("shelve", "2026-12-23T10:09:00Z", IVO),
    alarmChange("acknowledge", "2026-12-23T10:05:00Z", IVO, "live-62611"),
    alarmChange("acknowledge", "2026-12-23T09:00:00Z", MIRA),
  ]);

  expect(whoChangedAlarm(changes, "shelve", alarm)).toEqual(IVO);
  expect(whoChangedAlarm(changes, "acknowledge", alarm)).toBeNull();
  expect(
    whoChangedAlarm(changes, "acknowledge", { ...alarm, triggeredAt: "2026-12-23T08:59:00Z" }),
  ).toEqual(MIRA);
});

it("finds who released a Command", () => {
  const released = {
    mission: "live",
    action: "release",
    command_id: "17-operator",
    alarm_name: null,
    alarm_seq_num: null,
    at: "2026-12-23T11:05:44Z",
    by: IVO,
  };
  const changes = parseYamcsChanges([released]);

  expect(whoChangedCommand(changes, "release", "17-operator")).toEqual(IVO);
  expect(whoChangedCommand(changes, "remove", "17-operator")).toBeNull();
  expect(() => parseYamcsChanges([{ ...released, action: "format" }])).toThrow();
});
