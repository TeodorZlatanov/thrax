import { isRecord } from "../telemetry/yamcsApi";

export const FLEET_URL = "/api/fd/fleet";

/** The spacecraft colours of the design brief. None of them means a status. */
export const SPACECRAFT_COLOURS = {
  white: "#ebf8ff",
  pink: "#ff9edb",
  teal: "#4fd8d0",
  lime: "#c6e86a",
  indigo: "#8f9dff",
  sand: "#d8c3a5",
  copper: "#b9744c",
  olive: "#a0a24a",
} as const;

export type SpacecraftColour = keyof typeof SPACECRAFT_COLOURS;

/** A spacecraft model Thrax has figures for. */
export const SPACECRAFT_MODELS = ["3U", "6U", "8U", "16U"] as const;

export type SpacecraftModel = (typeof SPACECRAFT_MODELS)[number];

/** What tells one spacecraft from another on every screen. */
export type SpacecraftIdentity = {
  /** The Real Counterpart's catalogue number. */
  noradId: number;
  name: string;
  colour: SpacecraftColour;
  model: SpacecraftModel;
  /** Whether it carries an imager; one that doesn't takes no imager Commands. */
  hasImager: boolean;
};

/** One spacecraft of the fleet, flying or retired. */
export type Spacecraft = SpacecraftIdentity & {
  yamcsInstance: string;
  /** What the ops service keeps its records under: "live", or "live-62611". */
  mission: string;
  addedAt: string;
  retiredAt: string | null;
  canRetire: boolean;
  /** Whether the ground sends PING and DUMP at each of its Passes; BALKAN-2-SIM is flown by hand. */
  automaticPasses: boolean;
};

/** BALKAN-2-SIM, which always flies: the fleet until Flight Dynamics first answers. */
export const BALKAN_2: Spacecraft = {
  noradId: 69024,
  name: "BALKAN-2-SIM",
  colour: "white",
  model: "6U",
  hasImager: true,
  yamcsInstance: "thrax",
  mission: "live",
  addedAt: "2026-05-03T00:00:00Z",
  retiredAt: null,
  canRetire: false,
  automaticPasses: false,
};

function parseSpacecraft(value: unknown): Spacecraft {
  if (
    !isRecord(value) ||
    typeof value.norad_id !== "number" ||
    typeof value.name !== "string" ||
    typeof value.colour !== "string" ||
    !(value.colour in SPACECRAFT_COLOURS) ||
    !SPACECRAFT_MODELS.some((model) => model === value.model) ||
    typeof value.has_imager !== "boolean" ||
    typeof value.yamcs_instance !== "string" ||
    typeof value.mission !== "string" ||
    typeof value.added_at !== "string" ||
    (value.retired_at !== null && typeof value.retired_at !== "string") ||
    typeof value.can_retire !== "boolean" ||
    typeof value.automatic_passes !== "boolean"
  ) {
    throw new Error("Not a spacecraft");
  }
  return {
    noradId: value.norad_id,
    name: value.name,
    colour: value.colour as SpacecraftColour,
    model: value.model as SpacecraftModel,
    hasImager: value.has_imager,
    yamcsInstance: value.yamcs_instance,
    mission: value.mission,
    addedAt: value.added_at,
    retiredAt: value.retired_at,
    canRetire: value.can_retire,
    automaticPasses: value.automatic_passes,
  };
}

/** Check the fleet; throws on a bad shape, or on a fleet with nothing flying. */
export function parseFleet(body: unknown): Spacecraft[] {
  if (!Array.isArray(body)) throw new Error("Not a fleet");
  const fleet = body.map(parseSpacecraft);
  if (!fleet.some((each) => each.retiredAt === null)) throw new Error("Nothing is flying");
  return fleet;
}
