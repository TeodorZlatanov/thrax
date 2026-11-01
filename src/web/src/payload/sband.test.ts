import { describe, expect, it } from "vitest";

import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer, PassSummary } from "../passes/passesApi";
import type { Contact, StationLink } from "../telemetry/contactApi";
import { parseFileDownlinks } from "./payloadApi";
import { downlinkedToday, inProgress, nextSbandPass, noSbandNow } from "./sband";

const NOW = Date.parse("2026-10-30T00:10:00Z");

function pass(stationId: string, aos: string, los: string, sband: boolean): PassSummary {
  return { station_id: stationId, aos, los, sband } as PassSummary;
}

const STATIONS = [
  { id: "dubbo", name: "Dubbo" },
  { id: "svalbard", name: "Svalbard" },
] as GroundStation[];

describe("the next S-band Pass", () => {
  const answer = {
    kind: "passes",
    passes: [
      pass("dubbo", "2026-10-30T00:12:00Z", "2026-10-30T00:16:00Z", false),
      pass("svalbard", "2026-10-30T00:17:36Z", "2026-10-30T00:26:54Z", true),
    ],
  } as PassesAnswer;

  it("skips Passes over a station without S-band", () => {
    expect(nextSbandPass(answer, STATIONS, NOW)).toEqual({
      station: "SVALBARD",
      aos: "00:17:36 UTC",
      countdown: "in 7:36",
      now: false,
    });
  });

  it("says now while that Pass goes on, and none without predictions", () => {
    expect(nextSbandPass(answer, STATIONS, Date.parse("2026-10-30T00:20:00Z"))?.now).toBe(true);
    expect(nextSbandPass(null, STATIONS, NOW)).toBeNull();
  });
});

describe("why no S-band comes down", () => {
  const link = (sband: StationLink["sband"]) => ({ station_id: "x", sband }) as StationLink;
  const contact = (...links: StationLink[]) => ({ links }) as Contact;
  const sband = (noSband: "transmitter-off" | "below-margin" | null, margin = 10) => ({
    eb_n0_db: 20,
    link_margin_db: margin,
    frames_received: 0,
    frames_lost: 0,
    no_sband: noSband,
  });

  it("names the reason, or none while S-band comes down or no station is in contact", () => {
    expect(noSbandNow(contact(link(null)))).toBe("Not an S-band station");
    expect(noSbandNow(contact(link(sband("transmitter-off"))))).toBe("Transmitter off");
    expect(noSbandNow(contact(link(sband("below-margin", -2))))).toBe("Below the link margin");
    expect(noSbandNow(contact(link(null), link(sband(null))))).toBeNull();
    expect(noSbandNow(contact())).toBeNull();
  });
});

describe("the day's File Downlinks", () => {
  const downlinks = parseFileDownlinks([
    {
      id: "3",
      file_name: "IMG-000003-ALL",
      number: 3,
      state: "paused",
      bytes_received: 1,
      bytes_total: 200_000_000,
      started_at: "2026-10-30T00:05:00Z",
    },
    {
      id: "2",
      file_name: "IMG-000002-PAN",
      number: 2,
      state: "completed",
      bytes_received: 25_000_000,
      bytes_total: 25_000_000,
      started_at: "2026-10-30T00:01:00Z",
    },
    {
      id: "1",
      file_name: "IMG-000001-PAN",
      number: 1,
      state: "completed",
      bytes_received: 25_000_000,
      bytes_total: 25_000_000,
      started_at: "2026-10-29T23:50:00Z",
    },
  ]);

  it("sums what came down today, and counts what is still going", () => {
    expect(downlinkedToday(downlinks, NOW)).toBe(25_000_000);
    expect(inProgress(downlinks)).toBe(1);
  });
});
