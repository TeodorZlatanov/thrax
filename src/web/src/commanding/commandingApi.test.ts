import { describe, expect, it } from "vitest";

import { historyUrl, parseCommandHistory, parseCommandList } from "./commandingApi";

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
      },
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
  it("reads each Command's name, arguments and attributes, times in ms", () => {
    expect(parseCommandHistory(HISTORY)).toEqual([
      {
        id: "1793283176651-172.26.0.8-0",
        name: "PING",
        generationMs: Date.parse("2026-10-29T14:12:19.651Z"),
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

  it("asks for the 24 hours before the start of the minute, so the address changes once a minute", () => {
    const url = historyUrl(Date.parse("2026-10-29T14:12:19.651Z"));
    expect(url).toBe(
      "/yamcs/api/archive/thrax/commands?start=2026-10-28T14%3A12%3A00.000Z&limit=200",
    );
  });
});
