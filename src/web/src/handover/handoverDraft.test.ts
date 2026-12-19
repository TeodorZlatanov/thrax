import { describe, expect, it } from "vitest";

import { parseAlarms } from "../alarms/alarmsApi";
import { parseAnomalies } from "../anomalies/anomaliesApi";
import { parseCommandHistory, parseQueue } from "../commanding/commandingApi";
import { parseLogbook } from "../logbook/logbookApi";
import { parsePassLog } from "../stations/passLogApi";
import { parseHandover } from "./handoverApi";
import { type DraftInputs, handoverDraft, joinReports, reportSections } from "./handoverDraft";
import { RECORDED_DRAFT_SOURCES } from "./recordedDraftSources";

const FROM = Date.parse("2026-10-30T09:00:00Z");
const TO = Date.parse("2026-10-31T09:15:00Z");

const recorded: DraftInputs = {
  spacecraft: "BALKAN-2-SIM",
  fromMs: FROM,
  toMs: TO,
  passLog: parsePassLog(RECORDED_DRAFT_SOURCES.passLog),
  alarms: parseAlarms(RECORDED_DRAFT_SOURCES.realtimeAlarms, "realtime").map((alarm) => ({
    ...alarm,
    mission: "live",
  })),
  anomalies: parseAnomalies(RECORDED_DRAFT_SOURCES.anomalies),
  history: parseCommandHistory(RECORDED_DRAFT_SOURCES.history),
  queue: parseQueue(RECORDED_DRAFT_SOURCES.queue),
  schedule: [],
  notes: parseLogbook(RECORDED_DRAFT_SOURCES.notes),
};

describe("a handover draft", () => {
  const draft = handoverDraft(recorded);

  it("lists the passes that ended in the range, oldest first, with their link", () => {
    expect(draft.passes).toHaveLength(10);
    expect(draft.passes[0]).toMatchObject({
      station: "Plana",
      frames_received: 19,
      frames_lost: 0,
      cut: true,
    });
    expect(draft.passes.map((each) => Date.parse(each.aos))).toEqual(
      draft.passes.map((each) => Date.parse(each.aos)).toSorted((a, b) => a - b),
    );
  });

  it("lists every alarm still open, worst first, with its state", () => {
    expect(draft.open_alarms).toHaveLength(9);
    expect(draft.open_alarms[0]).toMatchObject({ level: "WARN", state: "UNACKNOWLEDGED" });
  });

  it("lists the Anomalies not yet closed", () => {
    expect(draft.open_anomalies.map((each) => each.number)).toEqual([3, 2, 1]);
  });

  it("lists the Commands sent in the range, oldest first, and none from before it", () => {
    expect(draft.commands_sent).toEqual([
      {
        spacecraft: "BALKAN-2-SIM",
        command: "DUMP",
        arguments: "from=2026-10-30 08:40:00 to=2026-10-30 09:12:00",
        sent_at: "2026-10-30T09:13:52.927Z",
        stage: "COMPLETED",
      },
      {
        spacecraft: "BALKAN-2-SIM",
        command: "DUMP",
        arguments: "from=2026-10-31 06:54:00 to=2026-10-31 08:54:00",
        sent_at: "2026-10-31T08:54:19.692Z",
        stage: "COMPLETED",
      },
    ]);
    const later = handoverDraft({ ...recorded, fromMs: Date.parse("2026-10-31T00:00:00Z") });
    expect(later.commands_sent.map((each) => each.sent_at)).toEqual(["2026-10-31T08:54:19.692Z"]);
  });

  it("lists the notes written in the range, with an empty queue and Onboard Schedule", () => {
    expect(draft.notes.map((note) => note.text)).toEqual([
      "Battery fell to 86% through the eclipse; watching it next Pass.",
      "Correction to the note of 12:36 UTC: it was 84%, not 86%.",
      "Correction: this note and its correction were written by the Stage 16 browser check. They are not an observation of BALKAN-2-SIM.",
    ]);
    expect(draft.commands_queued).toEqual([]);
    expect(draft.schedule).toEqual([]);
  });

  it("has nothing timed in a range where nothing happened", () => {
    const quiet = handoverDraft({ ...recorded, fromMs: TO, toMs: TO + 60_000 });

    expect([quiet.passes, quiet.commands_sent, quiet.notes]).toEqual([[], [], []]);
    expect(quiet.open_alarms).toHaveLength(9);
  });

  it("is a report the ops service takes", () => {
    const signed = {
      id: 1,
      covers_from: new Date(FROM).toISOString(),
      covers_to: new Date(TO).toISOString(),
      report: draft,
      summary: "Quiet night",
      signed_at: new Date(TO).toISOString(),
      read_at: null,
    };

    expect(parseHandover(signed).report).toEqual(draft);
  });
});

describe("a report in words", () => {
  it("writes each section's items as lines", () => {
    const sections = reportSections(handoverDraft(recorded), TO);

    expect(sections.map((section) => [section.title, section.lines.length])).toEqual([
      ["Passes", 10],
      ["Open alarms", 9],
      ["Open Anomalies", 3],
      ["Commands sent", 2],
      ["Commands queued for the next Pass", 0],
      ["Onboard Schedule", 0],
      ["Notes", 3],
    ]);
    expect(sections[0].lines[0]).toBe(
      "Plana · 09:13:46 to 09:14:04 · 19 Frames, 0 lost, best 14.8 dB · cut",
    );
    expect(sections[3].lines[1]).toBe(
      "08:54:19 · DUMP from=2026-10-31 06:54:00 to=2026-10-31 08:54:00 · COMPLETED",
    );
    expect(sections[2].lines[2]).toBe(
      "AN-0001 · Browser test: sequence count jump on APID 100 · OPEN",
    );
  });

  it("names the spacecraft on each line once there are two", () => {
    const other = handoverDraft({ ...recorded, spacecraft: "BALKAN-1-SIM", passLog: [] });
    const joined = joinReports([handoverDraft(recorded), other]);

    const [passes, , , commands] = reportSections(joined, TO);

    expect(passes.lines[0]).toMatch(/^BALKAN-2-SIM · Plana · /);
    expect(commands.lines.map((line) => line.slice(0, 12))).toEqual([
      "BALKAN-2-SIM",
      "BALKAN-1-SIM",
      "BALKAN-2-SIM",
      "BALKAN-1-SIM",
    ]);
  });
});
