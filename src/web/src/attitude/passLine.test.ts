import { describe, expect, it } from "vitest";

import type { HistoryRow } from "../commanding/commandingView";
import type { PassSummary } from "../passes/passesApi";
import { commandDots, passLine, type PassLineInputs, shownLabels } from "./passLine";

const at = (time: string) => `2026-12-21T${time}Z`;
const NOW = Date.parse(at("10:10:00"));

function pass(station: string, aos: string, los: string): PassSummary {
  return {
    id: `${station}-${aos}`,
    station_id: station,
    aos: at(aos),
    los: at(los),
  } as PassSummary;
}

function row(sent: string, command: string, more: Partial<HistoryRow> = {}): HistoryRow {
  const sentMs = Date.parse(at(sent));
  const steps = [{ name: "Sent", status: "OK", time: sent }];
  return {
    id: sent,
    command,
    values: {},
    sentMs,
    stage: "COMPLETED",
    steps,
    ...more,
  } as HistoryRow;
}

const PLANA = pass("plana", "10:05:00", "10:15:00");
const LATER = pass("dubbo", "10:40:00", "10:50:00");
const INPUTS: PassLineInputs = {
  passes: [PLANA, LATER],
  lastPass: { stationName: "Svalbard", losMs: Date.parse(at("09:40:00")) },
  eclipses: [],
  history: [],
  stationNames: new Map([
    ["plana", "Plana"],
    ["svalbard", "Svalbard"],
    ["dubbo", "Dubbo"],
  ]),
  heardBy: "plana",
  nowMs: NOW,
};

describe("the line's two ends", () => {
  it("runs from AOS to LOS in a Pass", () => {
    const line = passLine(INPUTS);

    expect(line?.start).toEqual({ share: 0, name: "AOS PLANA", time: "10:05:00" });
    expect(line?.end).toEqual({ share: 1, name: "LOS", time: "10:15:00" });
    expect(line?.now).toBeCloseTo(0.5);
  });

  it("follows the station the Frames come through when two see the spacecraft", () => {
    const passes = [pass("svalbard", "10:02:00", "10:11:00"), PLANA];

    expect(passLine({ ...INPUTS, passes })?.start.name).toBe("AOS PLANA");
    expect(passLine({ ...INPUTS, passes, heardBy: null })?.start.name).toBe("AOS SVALBARD");
  });

  it("runs from the last LOS to the next AOS between Passes", () => {
    const line = passLine({ ...INPUTS, passes: [LATER], heardBy: null });

    expect(line?.start).toEqual({ share: 0, name: "LOS SVALBARD", time: "09:40:00" });
    expect(line?.end).toEqual({ share: 1, name: "AOS DUBBO", time: "10:40:00" });
    expect(line?.now).toBeCloseTo(0.5);
  });

  it("starts at midnight before any Pass is logged", () => {
    const line = passLine({ ...INPUTS, passes: [LATER], lastPass: null });

    expect(line?.start).toEqual({ share: 0, name: "Today", time: "00:00:00" });
  });

  it("has none with no Pass to come", () => {
    expect(passLine({ ...INPUTS, passes: [] })).toBeNull();
  });
});

describe("the eclipse on the line", () => {
  const eclipse = (entry: string, exit: string) => ({
    entry: at(entry),
    exit: at(exit),
    duration_s: 0,
  });

  it("darkens to the end when it outlasts the Pass, and names only where it begins", () => {
    const line = passLine({ ...INPUTS, eclipses: [eclipse("10:12:30", "10:45:00")] });

    expect(line?.eclipses).toEqual([{ from: 0.75, to: 1 }]);
    expect(line?.changes).toEqual([{ share: 0.75, name: "Eclipse", time: "10:12:30" }]);
  });

  it("darkens from the start when it began before, and names where the Sun returns", () => {
    const line = passLine({ ...INPUTS, eclipses: [eclipse("09:40:00", "10:07:30")] });

    expect(line?.eclipses).toEqual([{ from: 0, to: 0.25 }]);
    expect(line?.changes).toEqual([{ share: 0.25, name: "Sunlight", time: "10:07:30" }]);
  });

  it("counts one told twice once, and leaves out one that is elsewhere", () => {
    const line = passLine({
      ...INPUTS,
      eclipses: [
        eclipse("10:12:30", "10:45:00"),
        eclipse("08:00:00", "08:35:00"),
        eclipse("10:12:31", "10:45:01"),
      ],
    });

    expect(line?.eclipses).toHaveLength(1);
  });
});

describe("the Commands on the line", () => {
  it("shows each that went up in the Pass, at the time it was sent, oldest first", () => {
    const history = [
      row("10:09:00", "IMG_CAPTURE", { values: { bands: "PAN" }, stage: "ACCEPTED" }),
      row("10:07:30", "ADCS_MODE", { values: { mode: "NADIR" } }),
      row("10:04:59", "PING"),
    ];

    expect(passLine({ ...INPUTS, history })?.commands).toEqual([
      {
        id: "10:07:30",
        share: 0.25,
        name: "ADCS_MODE NADIR",
        time: "10:07:30",
        stage: "COMPLETED",
      },
      { id: "10:09:00", share: 0.4, name: "IMG_CAPTURE PAN", time: "10:09:00", stage: "ACCEPTED" },
    ]);
  });

  it("leaves out one that never went up: queued, removed, or refused for want of a link", () => {
    const history = [
      row("10:08:00", "PING", { stage: "QUEUED", steps: [] }),
      row("10:07:00", "PING", { stage: "REMOVED", steps: [] }),
      row("10:06:00", "PING", {
        stage: "FAILED",
        steps: [{ name: "Sent", status: "NOK", time: "10:06:00" }],
      }),
    ];

    expect(passLine({ ...INPUTS, history })?.commands).toEqual([]);
  });

  it("keeps only the name of a Command with long arguments", () => {
    const values = { latitude: "42.6977", longitude: "23.3219" };
    const history = [row("10:08:00", "ADCS_TARGET", { values })];

    expect(passLine({ ...INPUTS, history })?.commands[0].name).toBe("ADCS_TARGET");
  });
});

describe("the labels that fit", () => {
  const history = [
    row("10:08:06", "PING"),
    row("10:08:00", "ADCS_MODE", { values: { mode: "NADIR" } }),
    row("10:05:30", "TX_ON"),
  ];
  const eclipses = [{ entry: at("10:14:40"), exit: at("10:45:00"), duration_s: 0 }];

  it("stands Commands sent together side by side, the newest at its own time", () => {
    const line = passLine({ ...INPUTS, history })!;
    const at = (widthPx: number) => commandDots(line, widthPx).map(({ xPx }) => Math.round(xPx));

    // 6 s apart is 7 px here, and 40 px on a line with the room.
    expect(at(700)).toEqual([35, 193, 217]);
    expect(at(4000)).toEqual([200, 1200, 1240]);
  });

  it("keeps the first of them on the line, and each apart from the next", () => {
    const rush = [3, 2, 1].map((second) => row(`10:05:0${second}`, "PING"));

    const dots = commandDots(passLine({ ...INPUTS, history: rush })!, 700);

    expect(dots.map(({ xPx }) => xPx)).toEqual([0, 24, 48]);
  });

  it("drops the older of two names that would overlap", () => {
    const line = passLine({ ...INPUTS, history })!;

    const shown = shownLabels(line, commandDots(line, 700), 700);

    expect([...shown.dots].map((mark) => mark.name)).toEqual(["PING", "TX_ON"]);
  });

  it("drops an eclipse too near an end, and shows it with room", () => {
    const line = passLine({ ...INPUTS, eclipses })!;

    expect(shownLabels(line, [], 700).changes.size).toBe(0);
    expect(shownLabels(line, [], 6000).changes.size).toBe(1);
  });
});
