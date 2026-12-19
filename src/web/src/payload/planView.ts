import { formatCountdown, formatPassTime } from "../passes/passTimes";
import { sizeText } from "./payloadView";
import type { DraftPlan, ImagingPlans, PlannedCapture } from "./plansApi";

/** One capture as the Imaging Plan card lists it. */
export type CaptureRow = {
  id: number;
  area: string;
  /** "09:14:02 UTC", with the date when it isn't today. */
  when: string;
  bands: string;
  size: string;
  /** "Slew from 09:09:02" */
  slew: string;
  /** In one of the plan's problems: the row is marked. */
  marked: boolean;
};

/** The Draft's captures in time order, as rows, marking the ones a problem is about. */
export function captureRows(draft: DraftPlan, nowMs: number): CaptureRow[] {
  const marked = new Set(draft.problems.flatMap((problem) => problem.capture_ids));
  return draft.captures.map((capture) => ({
    id: capture.id,
    area: capture.area_name,
    when: `${formatPassTime(capture.capture_at, nowMs)} UTC`,
    bands: capture.bands,
    size: sizeText(capture.size_bytes),
    slew: `Slew from ${formatPassTime(capture.slew_at, nowMs)}`,
    marked: marked.has(capture.id),
  }));
}

/** The plan's size against the Payload Store's free space. */
export function spaceLine(draft: DraftPlan): string {
  const total = sizeText(draft.total_bytes);
  return draft.free_bytes === null
    ? `${total} · free space not known yet`
    : `${total} of ${sizeText(draft.free_bytes)} free`;
}

/** Why Uplink plan is disabled, as the line beside it says; null when the plan can go. */
export function uplinkBlocked(draft: DraftPlan): string | null {
  if (draft.captures.length === 0) return "Add a capture from Areas of Interest first";
  return draft.problems[0]?.text ?? null;
}

/** The confirmation before the plan's Commands go to the Onboard Schedule. */
export function uplinkConfirmation(
  draft: DraftPlan,
  sendNow: boolean,
): { title: string; body: string } {
  return {
    title: `Uplink ${draft.commands.length} Commands to the Onboard Schedule?`,
    body: sendNow
      ? "They go up now and run at their times onboard. Delete an entry on Onboard Schedule to stop it."
      : "No station hears the spacecraft now: they wait in the next-pass queue and go up at the next Pass.",
  };
}

/** A planned capture's outcome chip: its words and tone. */
export function outcomeChip(capture: PlannedCapture): { text: string; tone: string } {
  if (capture.outcome === "captured") {
    return {
      text:
        capture.image_number === null
          ? "Captured"
          : `Captured · IMG-${String(capture.image_number).padStart(6, "0")}-${capture.bands}`,
      tone: "nominal",
    };
  }
  if (capture.outcome === "missed") return { text: "Missed", tone: "warning" };
  return { text: "Waiting", tone: "info" };
}

/** The soonest uplinked capture still to come: "Next capture SOFIA in 2:14:05"; null with none. */
export function nextCapture(plans: ImagingPlans | null, nowMs: number): string | null {
  const next = (plans?.uplinked ?? [])
    .flatMap((plan) => plan.captures)
    .filter((capture) => capture.outcome === "waiting" && Date.parse(capture.capture_at) > nowMs)
    .sort((a, b) => Date.parse(a.capture_at) - Date.parse(b.capture_at))[0];
  if (next === undefined) return null;
  const countdown = formatCountdown(Date.parse(next.capture_at) - nowMs);
  return `Next capture ${next.area_name.toUpperCase()} in ${countdown}`;
}

/** Each uplinked capture still to come, as the globe marks it: "SOFIA 08:38". */
export function plannedCaptureMarks(
  plans: ImagingPlans | null,
  nowMs: number,
): { longitudeDeg: number; latitudeDeg: number; label: string }[] {
  return (plans?.uplinked ?? [])
    .flatMap((plan) => plan.captures)
    .filter((capture) => capture.outcome === "waiting" && Date.parse(capture.capture_at) > nowMs)
    .map((capture) => ({
      longitudeDeg: capture.longitude_deg,
      latitudeDeg: capture.latitude_deg,
      label: `${capture.area_name.toUpperCase()} ${capture.capture_at.slice(11, 16)}`,
    }));
}
