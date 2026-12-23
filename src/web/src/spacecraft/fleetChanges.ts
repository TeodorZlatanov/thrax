import {
  type Spacecraft,
  SPACECRAFT_COLOURS,
  type SpacecraftColour,
  type SpacecraftModel,
} from "../mission/fleetApi";
import { FLEET_URL } from "../mission/fleetApi";
import type { Priority } from "../passPlan/passPlanApi";
import { isRecord } from "../telemetry/yamcsApi";
import { askThrax } from "../session/askThrax";

/** The most spacecraft that fly at once, as Flight Dynamics refuses a ninth. */
export const MOST_FLYING = 8;

/** A satellite's orbit, shown before anything is added. */
export type FoundOrbit = {
  noradId: number;
  objectName: string;
  epoch: string;
  ageHours: number;
  meanAltitudeKm: number;
  inclinationDeg: number;
  /** Why it can't be added; null when it can. */
  problem: string | null;
};

/** What the Operator chooses for a new spacecraft. */
export type NewSpacecraft = {
  noradId: number;
  name: string;
  colour: SpacecraftColour;
  model: SpacecraftModel;
  hasImager: boolean;
};

const UNREACHABLE = "Couldn't reach Flight Dynamics. Try again.";

/** A change sent to Flight Dynamics' fleet: the method and its JSON body. */
type FleetChange = { method: "POST" | "PUT"; body: object };

async function ask(url: string, change?: FleetChange): Promise<unknown> {
  const response = await askThrax(
    url,
    change === undefined
      ? {}
      : {
          method: change.method,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(change.body),
        },
  ).catch(() => {
    throw new Error(UNREACHABLE);
  });
  const answer: unknown = await response.json().catch(() => null);
  if (response.ok) return answer;
  const detail = isRecord(answer) ? answer.detail : null;
  throw new Error(typeof detail === "string" ? detail : UNREACHABLE);
}

/** Look a satellite up on CelesTrak; rejects with the reason it can't be found or asked for. */
export async function lookUp(noradId: number): Promise<FoundOrbit> {
  const found = await ask(`${FLEET_URL}/lookup/${noradId}`);
  if (
    !isRecord(found) ||
    typeof found.norad_id !== "number" ||
    typeof found.object_name !== "string" ||
    typeof found.epoch !== "string" ||
    typeof found.age_hours !== "number" ||
    typeof found.mean_altitude_km !== "number" ||
    typeof found.inclination_deg !== "number" ||
    (found.problem !== null && typeof found.problem !== "string")
  ) {
    throw new Error("Flight Dynamics sent an unexpected orbit.");
  }
  return {
    noradId: found.norad_id,
    objectName: found.object_name,
    epoch: found.epoch,
    ageHours: found.age_hours,
    meanAltitudeKm: found.mean_altitude_km,
    inclinationDeg: found.inclination_deg,
    problem: found.problem,
  };
}

/** Add a spacecraft; rejects with the reason it is refused. */
export async function addSpacecraft(added: NewSpacecraft): Promise<void> {
  await ask(FLEET_URL, {
    method: "POST",
    body: {
      norad_id: added.noradId,
      name: added.name,
      colour: added.colour,
      model: added.model,
      has_imager: added.hasImager,
    },
  });
}

/** Stop flying a spacecraft for good; rejects with the reason it is refused. */
export async function retireSpacecraft(noradId: number): Promise<void> {
  await ask(`${FLEET_URL}/${noradId}/retire`, { method: "POST", body: {} });
}

/** Turn a spacecraft's Automatic Passes on or off; rejects with the reason it is refused. */
export async function switchAutomaticPasses(noradId: number, on: boolean): Promise<void> {
  await ask(`${FLEET_URL}/${noradId}/automatic-passes`, { method: "PUT", body: { on } });
}

/** Set how much a spacecraft's Passes weigh in the Pass plan; rejects with the reason. */
export async function setPriority(noradId: number, priority: Priority): Promise<void> {
  await ask(`${FLEET_URL}/${noradId}/priority`, { method: "PUT", body: { priority } });
}

/** The catalogue number typed, or null when it isn't one. */
export function noradIdOf(text: string): number | null {
  const typed = text.trim();
  return /^[1-9]\d{0,8}$/.test(typed) ? Number(typed) : null;
}

/** The name Thrax offers for a satellite: its own with -SIM, in what a name allows. */
export function simName(objectName: string): string {
  const kept = objectName
    .toUpperCase()
    .replace(/[^A-Z0-9-]+/g, " ")
    .trim()
    .slice(0, 20)
    .trim();
  return kept === "" ? "" : `${kept}-SIM`;
}

/** Why a name can't be used, or null when it can. */
export function nameProblem(name: string, fleet: readonly Spacecraft[]): string | null {
  if (!/^[A-Z0-9][A-Z0-9 -]{0,23}-SIM$/.test(name)) {
    return "Use capitals, digits, spaces and hyphens, ending in -SIM";
  }
  return fleet.some((each) => each.name === name) ? `There is a ${name} already` : null;
}

/** The colours no flying spacecraft has. */
export function freeColours(fleet: readonly Spacecraft[]): SpacecraftColour[] {
  const taken = new Set(fleet.filter((each) => each.retiredAt === null).map((each) => each.colour));
  return (Object.keys(SPACECRAFT_COLOURS) as SpacecraftColour[]).filter((each) => !taken.has(each));
}
