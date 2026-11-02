import { CATSAT_PARAMETERS, type CatSatParameter, FIRST_PLOTS } from "./catsatParameters";
import type { ReplayKind } from "./replayApi";

/** A parameter S16 can plot: CatSat's by subsystem, or one of ESA's anonymised channels. */
export type ReplayParameter = Omit<CatSatParameter, "group"> & { group: string };

/** Mission 2's 100 channels, unitless: ESA anonymised and scaled them. */
export const ESA_CHANNELS: readonly ReplayParameter[] = Array.from({ length: 100 }, (_, index) => ({
  name: `CHANNEL_${index + 1}`,
  label: `Channel ${index + 1}`,
  group: "Mission 2",
  unit: "",
}));

const PARAMETERS: Record<ReplayKind, readonly ReplayParameter[]> = {
  catsat: CATSAT_PARAMETERS,
  esa: ESA_CHANNELS,
};

/** The plots each kind of Replay opens with. */
export const FIRST_PLOTS_OF: Record<ReplayKind, readonly string[]> = {
  catsat: FIRST_PLOTS,
  esa: ["CHANNEL_1", "CHANNEL_2", "CHANNEL_3", "CHANNEL_4"],
};

/** The picker's options for a kind of Replay: CatSat's led by their group, ESA's by number. */
export function parameterOptionsFor(kind: ReplayKind): { value: string; label: string }[] {
  return PARAMETERS[kind].map((each) => ({
    value: each.name,
    label: kind === "catsat" ? `${each.group} · ${each.label}` : each.label,
  }));
}

/** A kind's parameter by name; its first, for a name it doesn't know. */
export function parameterInfo(kind: ReplayKind, name: string): ReplayParameter {
  const known = PARAMETERS[kind];
  return known.find((each) => each.name === name) ?? known[0];
}
