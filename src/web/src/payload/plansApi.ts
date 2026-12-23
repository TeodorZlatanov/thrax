import { opsMissionUrl, type MissionAddresses } from "../mission/missionAddresses";
import { isRecord } from "../telemetry/yamcsApi";
import type { Bands } from "./payloadApi";
import { askThrax } from "../session/askThrax";

/** The ADCS mode a plan leaves BALKAN-2-SIM in after its last capture. */
export type EndingMode = "NADIR" | "SUN";

/** One planned capture, as the ops service keeps it; times are the mission's UTC. */
export type PlannedCapture = {
  id: number;
  area_id: string;
  area_name: string;
  latitude_deg: number;
  longitude_deg: number;
  /** The Imaging Opportunity it captures, by Flight Dynamics' id. */
  opportunity_id: string;
  opportunity_start: string;
  opportunity_end: string;
  capture_at: string;
  bands: Bands;
  command_ids: string[];
  outcome: "waiting" | "captured" | "missed";
  /** The Image its capture report brought; null until one does. */
  image_number: number | null;
  size_bytes: number;
  /** When its ADCS_TARGET runs: 5 minutes before the capture. */
  slew_at: string;
};

/** One Command a plan puts in the Onboard Schedule, with its arguments as the form takes them. */
export type PlanCommand = {
  name: "ADCS_TARGET" | "IMG_CAPTURE" | "ADCS_MODE";
  args: Record<string, string>;
  run_at: string;
  capture_id: number | null;
};

/** A plan, its captures in time order, and its state. */
export type ImagingPlan = {
  id: number;
  state: "draft" | "uplinked";
  ending_adcs_mode: EndingMode;
  created_at: string;
  uplinked_at: string | null;
  captures: PlannedCapture[];
};

/** The Draft, with the Commands it would send and why it can't be sent yet. */
export type DraftPlan = ImagingPlan & {
  total_bytes: number;
  /** The Payload Store's free space from the newest Housekeeping; null before any. */
  free_bytes: number | null;
  commands: PlanCommand[];
  problems: { text: string; capture_ids: number[] }[];
};

/** `GET /api/ops/imaging-plans`: the Draft, then the uplinked plans, newest first. */
export type ImagingPlans = { draft: DraftPlan; uplinked: ImagingPlan[] };

/** The mission's Imaging Plans, from the ops service. */
export function plansUrl(addresses: MissionAddresses): string {
  return opsMissionUrl(addresses, "/api/ops/imaging-plans");
}

function isCapture(value: unknown): value is PlannedCapture {
  return (
    isRecord(value) &&
    Number.isInteger(value.id) &&
    ["area_id", "area_name", "capture_at", "slew_at", "bands", "outcome"].every(
      (name) => typeof value[name] === "string",
    ) &&
    Number.isFinite(value.size_bytes) &&
    Array.isArray(value.command_ids)
  );
}

function isPlan(value: unknown): value is ImagingPlan {
  return (
    isRecord(value) &&
    Number.isInteger(value.id) &&
    (value.state === "draft" || value.state === "uplinked") &&
    (value.ending_adcs_mode === "NADIR" || value.ending_adcs_mode === "SUN") &&
    Array.isArray(value.captures) &&
    value.captures.every(isCapture)
  );
}

/** Check the ops service's Imaging Plans; throws when the answer isn't them. */
export function parsePlans(body: unknown): ImagingPlans {
  const draft: unknown = isRecord(body) ? body.draft : null;
  if (
    !isRecord(body) ||
    !isPlan(draft) ||
    !Array.isArray((draft as Record<string, unknown>).commands) ||
    !Array.isArray((draft as Record<string, unknown>).problems) ||
    !Number.isFinite((draft as Record<string, unknown>).total_bytes) ||
    !Array.isArray(body.uplinked) ||
    !body.uplinked.every(isPlan)
  ) {
    throw new Error("The ops service sent unexpected Imaging Plans");
  }
  return body as ImagingPlans;
}

async function change(url: string, method: string, body?: object): Promise<ImagingPlans> {
  let response: Response;
  try {
    response = await askThrax(url, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Couldn't reach the ops service. Try again.");
  }
  const answer: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = isRecord(answer) ? answer.detail : null;
    throw new Error(typeof detail === "string" ? detail : "The ops service refused. Try again.");
  }
  return parsePlans(answer);
}

/** Add a capture of an Imaging Opportunity, at its best moment, to the Draft. */
export function addCapture(
  addresses: MissionAddresses,
  opportunityId: string,
  bands: Bands,
): Promise<ImagingPlans> {
  return change(opsMissionUrl(addresses, "/api/ops/imaging-plans/draft/captures"), "POST", {
    opportunity_id: opportunityId,
    bands,
  });
}

/** Take a capture out of the Draft. */
export function removeCapture(addresses: MissionAddresses, id: number): Promise<ImagingPlans> {
  return change(opsMissionUrl(addresses, `/api/ops/imaging-plans/draft/captures/${id}`), "DELETE");
}

/** Set the ADCS mode the Draft ends in. */
export function setEnding(addresses: MissionAddresses, mode: EndingMode): Promise<ImagingPlans> {
  return change(opsMissionUrl(addresses, "/api/ops/imaging-plans/draft"), "PUT", {
    ending_adcs_mode: mode,
  });
}

/** Record the Draft's Commands as sent, by their Yamcs ids in the Draft's order. */
export function recordUplink(
  addresses: MissionAddresses,
  commandIds: readonly string[],
): Promise<ImagingPlans> {
  return change(opsMissionUrl(addresses, "/api/ops/imaging-plans/draft/uplinked"), "POST", {
    command_ids: commandIds,
  });
}
