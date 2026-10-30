import {
  type CommandArgument,
  decodeBase64,
  fail,
  YAMCS_API,
  YAMCS_INSTANCE,
} from "../commanding/commandingApi";
import { isRecord } from "../telemetry/yamcsApi";

/** One entry of a list report: when it runs, and the Command it names by APID and sequence count. */
export type ReportedEntry = { runAtMs: number; apid: number; sequenceCount: number };

/** BALKAN-2-SIM's latest list report (TM[11,13]). */
export type ScheduleReport = {
  /** When BALKAN-2-SIM made it, by its own clock. */
  generationMs: number;
  /** Soonest first, as the Onboard Schedule keeps them. */
  entries: ReportedEntry[];
};

/** The latest list report Yamcs archived, whenever it came down. */
export const SCHEDULE_REPORT_URL = `${YAMCS_API}/archive/${YAMCS_INSTANCE}/packets?name=%2FBALKAN2%2Fschedule_report&order=desc&limit=1`;

/** The Onboard Schedule's own Commands, which the add entry form doesn't offer. */
export const SCHEDULE_LIST = { qualifiedName: "/BALKAN2/SCHEDULE_LIST", arguments: [] };
export const SCHEDULE_ENABLE = { qualifiedName: "/BALKAN2/SCHEDULE_ENABLE", arguments: [] };
export const SCHEDULE_DISABLE = { qualifiedName: "/BALKAN2/SCHEDULE_DISABLE", arguments: [] };

/** Where the schedule's state and the Mode come from: Housekeeping's latest values in Yamcs. */
export const STATE_VALUES_URL = `${YAMCS_API}/processors/${YAMCS_INSTANCE}/realtime/parameters:batchGet`;
export const STATE_VALUES_BODY = JSON.stringify({
  id: [{ name: "/BALKAN2/SCHEDULE_STATE" }, { name: "/BALKAN2/OBC_MODE" }],
  fromCache: true,
});
export const SCHEDULE_DELETE = {
  qualifiedName: "/BALKAN2/SCHEDULE_DELETE",
  arguments: [
    { name: "entry_apid", kind: "integer", min: 0, max: 2047, unit: "" },
    { name: "entry_sequence_count", kind: "integer", min: 0, max: 16383, unit: "" },
  ] satisfies CommandArgument[],
};

/** The values SCHEDULE_DELETE takes to delete the entry with this request ID. */
export function deleteValues(apid: number, sequenceCount: number): Record<string, string> {
  return { entry_apid: String(apid), entry_sequence_count: String(sequenceCount) };
}

// After the primary header (6) and the PUS-C TM secondary header (13): N, then 12 octets an entry,
// the release time (4 octets of Unix seconds, 2 of 1/65536 s), source ID, APID and sequence count.
const COUNT_OCTET = 19;
const ENTRY_OCTETS = 12;
const FRACTIONS_PER_SECOND = 65_536;

function scheduleReport(packet: unknown): ScheduleReport {
  if (
    !isRecord(packet) ||
    typeof packet.packet !== "string" ||
    typeof packet.generationTime !== "string"
  ) {
    fail("list report");
  }
  const generationMs = Date.parse(packet.generationTime);
  const octets = decodeBase64(packet.packet);
  const count = octets.length > COUNT_OCTET ? octets[COUNT_OCTET] : -1;
  if (
    Number.isNaN(generationMs) ||
    count < 0 ||
    octets.length < COUNT_OCTET + 1 + count * ENTRY_OCTETS
  ) {
    fail("list report");
  }
  const word = (at: number) => (octets[at] << 8) | octets[at + 1];
  const entries = Array.from({ length: count }, (_, index) => {
    const at = COUNT_OCTET + 1 + index * ENTRY_OCTETS;
    const seconds = word(at) * 65_536 + word(at + 2);
    return {
      runAtMs: Math.round((seconds + word(at + 4) / FRACTIONS_PER_SECOND) * 1000),
      apid: word(at + 8) & 0x7ff,
      sequenceCount: word(at + 10) & 0x3fff,
    };
  });
  return { generationMs, entries };
}

/** Check Yamcs's answer for the latest list report: null when none has come down yet. */
export function parseScheduleReport(body: unknown): ScheduleReport | null {
  if (!isRecord(body)) fail("list report");
  const packets = body.packet ?? [];
  if (!Array.isArray(packets)) fail("list report");
  return packets.length === 0 ? null : scheduleReport(packets[0]);
}
