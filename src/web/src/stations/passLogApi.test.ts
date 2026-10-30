import { describe, expect, it } from "vitest";

import { parsePassLog } from "./passLogApi";

// Two passes in the shape the emulator's `GET /api/stations/passes` answers with.
const ANSWER = [
  {
    station_id: "satnogs-4111",
    station_name: "SatNOGS Plyachka",
    aos: "2026-10-30T11:40:12Z",
    los: "2026-10-30T11:51:03Z",
    frames_received: 512,
    frames_lost: 41,
    command_frames_sent: 0,
    best_link_margin_db: 6.83,
    best_uplink_margin_db: null,
    cut: false,
  },
  {
    station_id: "plana",
    station_name: "Plana",
    aos: "2026-10-30T11:39:40Z",
    los: "2026-10-30T11:50:10Z",
    frames_received: 600,
    frames_lost: 0,
    command_frames_sent: 2,
    best_link_margin_db: 22.4,
    best_uplink_margin_db: 37.9,
    cut: true,
  },
];

describe("the pass log answer", () => {
  it("is taken as it comes, newest first", () => {
    expect(parsePassLog(ANSWER)).toEqual(ANSWER);
    expect(parsePassLog([])).toEqual([]);
  });

  it("is refused when it isn't a list of logged passes", () => {
    expect(() => parsePassLog({ passes: ANSWER })).toThrow("Not a pass log answer");
    expect(() => parsePassLog([{ ...ANSWER[0], los: "soon" }])).toThrow();
    expect(() => parsePassLog([{ ...ANSWER[1], best_uplink_margin_db: "37.9" }])).toThrow();
    expect(() => parsePassLog([{ ...ANSWER[1], cut: undefined }])).toThrow();
  });
});
