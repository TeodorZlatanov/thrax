import type { Spacecraft, SpacecraftIdentity } from "../mission/fleetApi";
import type { PassesAnswer } from "../passes/passesApi";
import { passesInProgress } from "../passes/passTimes";
import type { Contact } from "../telemetry/contactApi";

/**
 * The Active spacecraft's passes in progress whose station serves another spacecraft now, as
 * pairs of the pass's id and that spacecraft's name.
 */
export function servingOther(
  passes: PassesAnswer | null,
  contact: Contact | null,
  fleet: readonly Spacecraft[],
  active: Pick<SpacecraftIdentity, "noradId">,
  nowMs: number,
): [string, string][] {
  if (passes?.kind !== "passes" || contact === null) return [];
  return passesInProgress(passes.passes, nowMs).flatMap((pass): [string, string][] => {
    const serving = contact.stations.find((each) => each.station_id === pass.station_id)?.serving;
    if (serving === undefined || serving === null || serving === active.noradId) return [];
    const name = fleet.find((each) => each.noradId === serving)?.name ?? `NORAD ${serving}`;
    return [[pass.id, name]];
  });
}
