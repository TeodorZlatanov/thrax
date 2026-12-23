import { afterEach, describe, expect, it, vi } from "vitest";

import { LIVE_ADDRESSES } from "../mission/missionAddresses";
import {
  commandArgs,
  issueCommand,
  releaseCommand,
  removeCommand,
  COMMAND_HISTORY,
  parseCommandHistory,
  parseCommandList,
  parseQueue,
  parseVerificationReports,
  libraryFor,
  libraryGroups,
  type LibraryCommand,
} from "./commandingApi";

// Trimmed from Yamcs 5.13.7's real answers.
const COMMAND_LIST = {
  commands: [
    {
      name: "PING",
      qualifiedName: "/BALKAN2/PING",
      shortDescription: "Ask BALKAN-2-SIM to answer, to check it is listening.",
      abstract: false,
      ancillaryData: { "Thrax:Group": { value: "TEST", mimeType: "text/plain" } },
    },
    { name: "HIDDEN", qualifiedName: "/BALKAN2/HIDDEN", abstract: false },
  ],
  totalSize: 2,
};

const HISTORY = {
  commands: [
    {
      id: "1793283176651-172.26.0.8-0",
      commandName: "/BALKAN2/PING",
      origin: "172.26.0.8",
      generationTime: "2026-10-29T14:12:19.651Z",
      assignments: [
        { name: "apid", value: { type: "UINT32", uint32Value: 100 }, userInput: false },
        { name: "mode", value: { type: "STRING", stringValue: "SAFE" }, userInput: true },
      ],
      attr: [
        { name: "Acknowledge_Sent_Status", value: { type: "STRING", stringValue: "OK" } },
        {
          name: "Acknowledge_Sent_Time",
          value: {
            type: "TIMESTAMP",
            stringValue: "2026-10-29T14:12:19.655Z",
            timestampValue: "1793283176655",
          },
        },
        { name: "ccsds-seqcount", value: { type: "SINT32", sint32Value: 7 } },
        { name: "binary", value: { type: "BINARY", binaryValue: "GGTAAQAGLxEBAADYqQ==" } },
      ],
    },
  ],
};

describe("Yamcs's Command list", () => {
  it("keeps the Commands with a group, with their description", () => {
    expect(parseCommandList(COMMAND_LIST)).toEqual([
      {
        name: "PING",
        qualifiedName: "/BALKAN2/PING",
        description: "Ask BALKAN-2-SIM to answer, to check it is listening.",
        group: "TEST",
        arguments: [],
        risky: { kind: "never" },
      },
    ]);
  });

  it("reads each argument's kind, range, unit and choices, and when a Command is risky", () => {
    const [setMode, interval] = parseCommandList({
      commands: [
        {
          name: "SET_MODE",
          qualifiedName: "/BALKAN2/SET_MODE",
          ancillaryData: {
            "Thrax:Group": { value: "MODE" },
            "Thrax:Risky": { value: "mode=SAFE" },
          },
          argument: [
            {
              name: "mode",
              type: {
                engType: "enumeration",
                enumValue: [
                  { value: "1", label: "NOMINAL" },
                  { value: "2", label: "SAFE" },
                ],
              },
            },
          ],
        },
        {
          name: "HK_INTERVAL",
          qualifiedName: "/BALKAN2/HK_INTERVAL",
          ancillaryData: { "Thrax:Group": { value: "HOUSEKEEPING" } },
          argument: [
            {
              name: "interval",
              type: { engType: "integer", rangeMin: 1, rangeMax: 60, unitSet: [{ unit: "s" }] },
            },
          ],
        },
      ],
    });

    expect(setMode).toMatchObject({
      arguments: [{ name: "mode", kind: "enumeration", choices: ["NOMINAL", "SAFE"] }],
      risky: { kind: "when", argument: "mode", value: "SAFE" },
    });
    expect(interval.arguments).toEqual([
      { name: "interval", kind: "integer", min: 1, max: 60, unit: "s" },
    ]);
  });

  it("sends integers as numbers and Modes as their labels", () => {
    const [interval] = parseCommandList({
      commands: [
        {
          name: "HK_INTERVAL",
          qualifiedName: "/BALKAN2/HK_INTERVAL",
          ancillaryData: { "Thrax:Group": { value: "HOUSEKEEPING" } },
          argument: [{ name: "interval", type: { engType: "integer", rangeMin: 1, rangeMax: 60 } }],
        },
      ],
    });

    expect(commandArgs(interval, { interval: "10" })).toEqual({ interval: 10 });
  });

  it("reads a float argument as a decimal with its range, and sends it as a number", () => {
    const [target] = parseCommandList({
      commands: [
        {
          name: "ADCS_TARGET",
          qualifiedName: "/BALKAN2/ADCS_TARGET",
          ancillaryData: { "Thrax:Group": { value: "ADCS" } },
          argument: [
            {
              name: "latitude",
              type: { engType: "float", rangeMin: -90, rangeMax: 90, unitSet: [{ unit: "deg" }] },
            },
          ],
        },
      ],
    });

    expect(target.arguments).toEqual([
      { name: "latitude", kind: "decimal", min: -90, max: 90, unit: "deg" },
    ]);
    expect(commandArgs(target, { latitude: "42.6977" })).toEqual({ latitude: 42.6977 });
  });

  it("reads a time argument, and sends it as Yamcs reads a time", () => {
    const [dump] = parseCommandList({
      commands: [
        {
          name: "DUMP",
          qualifiedName: "/BALKAN2/DUMP",
          ancillaryData: { "Thrax:Group": { value: "ONBOARD STORE" } },
          argument: [
            { name: "from", type: { engType: "time" } },
            { name: "to", type: { engType: "time" } },
          ],
        },
      ],
    });

    expect(dump.arguments).toEqual([
      { name: "from", kind: "time" },
      { name: "to", kind: "time" },
    ]);
    expect(
      commandArgs(dump, { from: "2026-10-30 03:00:00", to: " 2026-10-30 09:30:00 UTC " }),
    ).toEqual({ from: "2026-10-30T03:00:00Z", to: "2026-10-30T09:30:00Z" });
  });

  it("lists the groups in the app flow's order", () => {
    const named = (name: string, group: string) => ({
      name,
      qualifiedName: `/BALKAN2/${name}`,
      ancillaryData: { "Thrax:Group": { value: group } },
    });
    const commands = parseCommandList({
      commands: [
        named("HEATER", "THERMAL"),
        named("HK_ON", "HOUSEKEEPING"),
        named("ADCS_MODE", "ADCS"),
        named("TX_ON", "TRANSMITTER"),
        named("PING", "TEST"),
        named("SET_MODE", "MODE"),
      ],
    });

    expect(commands.map((command) => command.name)).toEqual([
      "PING",
      "SET_MODE",
      "HK_ON",
      "TX_ON",
      "ADCS_MODE",
      "HEATER",
    ]);
  });

  it("is empty when the database has no Commands", () => {
    expect(parseCommandList({ totalSize: 0 })).toEqual([]);
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseCommandList(null)).toThrow();
    expect(() => parseCommandList({ commands: "PING" })).toThrow();
    expect(() => parseCommandList({ commands: [{ name: 3 }] })).toThrow();
  });
});

describe("Yamcs's command history", () => {
  it("hears changes to Commands queued before the screen opened, such as their release", () => {
    expect(COMMAND_HISTORY.subscription({ yamcsInstance: "thrax" }).options).toMatchObject({
      ignorePastCommands: false,
    });
    const queued = parseCommandHistory(HISTORY);

    // Yamcs 5.13.7 sends only what changed of a Command issued before the subscription.
    const [released] = COMMAND_HISTORY.change(queued, {
      id: "1793283176651-172.26.0.8-0",
      commandName: "/BALKAN2/PING",
      generationTime: "2026-10-29T14:12:19.651Z",
      attr: [{ name: "Acknowledge_Released_Status", value: { type: "STRING", stringValue: "OK" } }],
    });

    expect(released.attributes.Acknowledge_Released_Status).toBe("OK");
    expect(released.arguments).toEqual(queued[0].arguments);
  });

  it("reads each Command's name, arguments and attributes, times in ms", () => {
    expect(parseCommandHistory(HISTORY)).toEqual([
      {
        id: "1793283176651-172.26.0.8-0",
        name: "PING",
        generationMs: Date.parse("2026-10-29T14:12:19.651Z"),
        origin: "172.26.0.8",
        arguments: [{ name: "mode", value: "SAFE" }],
        attributes: {
          Acknowledge_Sent_Status: "OK",
          Acknowledge_Sent_Time: Date.parse("2026-10-29T14:12:19.655Z"),
          "ccsds-seqcount": 7,
          binary: "GGTAAQAGLxEBAADYqQ==",
        },
      },
    ]);
  });

  it("gives a time argument as its field takes it, so Send again can fill the form", () => {
    const [dump] = parseCommandHistory({
      commands: [
        {
          id: "1793343190212-172.26.0.8-0",
          commandName: "/BALKAN2/DUMP",
          generationTime: "2026-10-30T06:52:33.000Z",
          assignments: [
            { name: "service", value: { type: "UINT32", uint32Value: 15 }, userInput: false },
            {
              name: "from",
              value: {
                type: "TIMESTAMP",
                stringValue: "2026-10-30T06:42:00.000Z",
                timestampValue: "1793342557000",
              },
              userInput: true,
            },
          ],
        },
      ],
    });

    expect(dump.arguments).toEqual([{ name: "from", value: "2026-10-30 06:42:00" }]);
  });

  it("is empty with no Commands sent", () => {
    expect(parseCommandHistory({})).toEqual([]);
  });

  it("refuses an answer that isn't one", () => {
    expect(() => parseCommandHistory({ commands: {} })).toThrow();
    expect(() => parseCommandHistory({ commands: [{ id: 1 }] })).toThrow();
    const [command] = HISTORY.commands;
    expect(() =>
      parseCommandHistory({ commands: [{ ...command, generationTime: "soon" }] }),
    ).toThrow();
  });
});

describe("Yamcs's next-pass queue", () => {
  it("lists the held Commands oldest first, with the Operator's arguments", () => {
    const [command] = HISTORY.commands;
    const later = { ...command, id: "later", generationTime: "2026-10-29T14:20:00.000Z" };

    expect(parseQueue({ commands: [later, command] }).map((held) => held.id)).toEqual([
      command.id,
      "later",
    ]);
    expect(parseQueue({ commands: [command] })[0].values).toEqual({ mode: "SAFE" });
    expect(parseQueue({})).toEqual([]);
    expect(() => parseQueue({ commands: "PING" })).toThrow();
  });
});

describe("Yamcs's archived PUS 1 reports", () => {
  // An acceptance failure as Yamcs 5.13.7 archived it: "its time has passed", about sequence 15.
  const REFUSED = {
    packet: "CGTAAQATIAECAAEAAFgOSQuxNxhkwA8H+0E=",
    sequenceNumber: 140820481,
    id: { name: "/BALKAN2/acceptance_failure" },
    generationTime: "2026-10-29T17:46:33.693Z",
    size: 26,
  };

  it("reads each report's subtype, the Command it is about, its reason and when it was made", () => {
    expect(parseVerificationReports({ packet: [REFUSED] })).toEqual([
      {
        subtype: 2,
        apid: 100,
        sequenceCount: 15,
        reason: 7,
        generationMs: Date.parse("2026-10-29T17:46:33.693Z"),
      },
    ]);
  });

  it("is empty with no reports, and refuses an answer that isn't one", () => {
    expect(parseVerificationReports({})).toEqual([]);
    expect(() => parseVerificationReports({ packet: [{ ...REFUSED, packet: 3 }] })).toThrow();
    expect(() => parseVerificationReports({ packet: [{ ...REFUSED, packet: "AAAA" }] })).toThrow();
  });
});

describe("changing the queue", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function answering(response: Response) {
    return vi.spyOn(globalThis, "fetch").mockImplementation(() => Promise.resolve(response));
  }

  it("asks ops, for the mission, and never Yamcs itself", async () => {
    const fetch = answering(Response.json({ id: "1-ops-1" }));
    const mode = {
      name: "SET_MODE",
      arguments: [{ name: "mode", kind: "enumeration" as const, choices: ["NOMINAL", "SAFE"] }],
    };

    await issueCommand(LIVE_ADDRESSES, mode, { mode: "SAFE" }, Date.parse("2026-12-23T18:00:00Z"));
    await releaseCommand(LIVE_ADDRESSES, "1-ops-1");
    await removeCommand(LIVE_ADDRESSES, "2/odd");

    expect(fetch.mock.calls.map(([url, init]) => [init?.method, url])).toEqual([
      ["POST", "/api/ops/commands?mission=live"],
      ["POST", "/api/ops/commands/1-ops-1/release?mission=live"],
      ["DELETE", "/api/ops/commands/2%2Fodd?mission=live"],
    ]);
    expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toEqual({
      name: "SET_MODE",
      arguments: { mode: "SAFE" },
      run_at: "2026-12-23T18:00:00.000Z",
    });
  });

  it("rejects with Yamcs's own reason", async () => {
    answering(Response.json({ detail: "Value 900 is not in the range" }, { status: 409 }));

    await expect(releaseCommand(LIVE_ADDRESSES, "1-ops-1")).rejects.toThrow(
      "Value 900 is not in the range",
    );
  });
});

describe("the library of a spacecraft", () => {
  const command = (name: string, group: string): LibraryCommand => ({
    name,
    group,
    qualifiedName: `/BALKAN2/${name}`,
    description: "",
    risky: { kind: "never" },
    arguments: [],
  });
  const all = [
    command("PING", "TEST"),
    command("IMG_CAPTURE", "PAYLOAD"),
    command("FS_DOWNLINK", "S-BAND"),
    command("SCHEDULE_ADD", "SCHEDULE"),
  ];

  it("has no imager Commands when it carries none", () => {
    const names = (hasImager: boolean) => libraryFor(all, { hasImager }).map((each) => each.name);

    expect(names(true)).toEqual(["PING", "IMG_CAPTURE", "FS_DOWNLINK"]);
    expect(names(false)).toEqual(["PING"]);
  });
});

describe("the library's groups", () => {
  it("gather each group's Commands under one heading, in the order they first come", () => {
    const command = (name: string, group: string) =>
      ({ name, group, qualifiedName: `/BALKAN2/${name}` }) as LibraryCommand;

    const groups = libraryGroups([
      command("FS_DOWNLINK", "S-BAND"),
      command("IMG_CAPTURE", "PAYLOAD"),
      command("SBAND_TX", "S-BAND"),
    ]);

    expect(groups.map((each) => [each.name, each.commands.map(({ name }) => name)])).toEqual([
      ["S-BAND", ["FS_DOWNLINK", "SBAND_TX"]],
      ["PAYLOAD", ["IMG_CAPTURE"]],
    ]);
  });
});
