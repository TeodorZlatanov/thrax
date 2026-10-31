import type { MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "./yamcsApi";

/**
 * The newest Housekeeping packets in Yamcs's archive, each with the onboard time it carries and
 * when Yamcs received it. Live and between passes alike, the newest is the last one heard.
 */
export function newestHousekeepingUrl(addresses: MissionAddresses): string {
  return `/yamcs/api/archive/${addresses.yamcsInstance}/packets?name=%2FBALKAN2%2Fhousekeeping&order=desc&limit=5`;
}

/** The onboard clock's offset from the Sim Clock, as the ground last measured it. */
export type OnboardOffset = {
  /** Seconds the onboard clock is ahead; negative when it is behind. */
  offsetS: number;
  /** When Yamcs received the packet it was measured from, in ms since the epoch. */
  measuredAtMs: number;
};

/**
 * Measure the onboard time offset from Yamcs's newest Housekeeping packets: the onboard time a
 * packet carries minus when Yamcs received it. Housekeeping goes down in the second it is sampled,
 * so the rest is a few milliseconds of transit. A dumped copy of the same minute arrives later,
 * so of the newest packets the first one received is the live one. Null before any packet.
 */
export function parseOnboardOffset(body: unknown): OnboardOffset | null {
  if (!isRecord(body)) throw new Error("Not a packet list");
  const packets = body.packet ?? [];
  if (!Array.isArray(packets)) throw new Error("The packet list has no packets");
  const timed = packets.map((packet) => {
    if (!isRecord(packet)) throw new Error("A packet isn't an object");
    const generationMs = Date.parse(String(packet.generationTime));
    const receptionMs = Date.parse(String(packet.receptionTime));
    if (Number.isNaN(generationMs) || Number.isNaN(receptionMs)) {
      throw new Error("A packet has no generation or reception time");
    }
    return { generationMs, receptionMs };
  });
  const newest = Math.max(...timed.map((packet) => packet.generationMs));
  const live = timed
    .filter((packet) => packet.generationMs === newest)
    .sort((a, b) => a.receptionMs - b.receptionMs)[0];
  if (live === undefined) return null;
  return { offsetS: (live.generationMs - live.receptionMs) / 1000, measuredAtMs: live.receptionMs };
}

/** The offset as S3 shows it: signed, to 0.1 s, "+1.0 s"; a rounded zero is "+0.0 s". */
export function formatOffset(offsetS: number): string {
  const tenths = Math.round(offsetS * 10);
  const sign = tenths < 0 ? "−" : "+";
  return `${sign}${(Math.abs(tenths) / 10).toFixed(1)} s`;
}

/** The UTC an onboard time falls at, with the offset last measured (taken as 0 when none was). */
export function utcFromOnboard(onboardMs: number, offset: OnboardOffset | null): number {
  return onboardMs - Math.round((offset?.offsetS ?? 0) * 1000);
}

/** The onboard time a UTC falls at, with the offset last measured (taken as 0 when none was). */
export function onboardFromUtc(utcMs: number, offset: OnboardOffset | null): number {
  return utcMs + Math.round((offset?.offsetS ?? 0) * 1000);
}

/**
 * The line under a time to run: the onboard time it is stored as, and the offset that converted
 * it, "Onboard 18:00:01.3 · offset +1.3 s"; before any Housekeeping, says the offset is a guess.
 */
export function onboardLine(utcMs: number, offset: OnboardOffset | null): string {
  const onboard = new Date(Math.round(onboardFromUtc(utcMs, offset) / 100) * 100)
    .toISOString()
    .slice(11, 21);
  const used = offset
    ? `offset ${formatOffset(offset.offsetS)}`
    : "offset not measured yet, taken as 0.0 s";
  return `Onboard ${onboard} · ${used}`;
}
