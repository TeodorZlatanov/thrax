import { formatCountdown, formatPassTime } from "../passes/passTimes";
import type {
  AreaOfInterest,
  ImagingOpportunity,
  OpportunitiesAnswer,
  Targets,
} from "./targetsApi";

/** One Imaging Opportunity as the Areas of Interest card says it. */
export type OpportunityText = {
  opportunity: ImagingOpportunity;
  /** The best moment: "09:14:02 UTC", with the date when it isn't today. */
  when: string;
  /** "in 2:14:05", or "now" while the window is open. */
  countdown: string;
  /** "12.3° off nadir" */
  offNadir: string;
  /** "Sun 34°" */
  sun: string;
};

/** One Area of Interest's row: the place, its next opportunity, and all of them. */
export type AreaRow = {
  area: AreaOfInterest;
  next: OpportunityText | null;
  opportunities: OpportunityText[];
};

/** How one opportunity reads at `nowMs`. */
export function opportunityText(opportunity: ImagingOpportunity, nowMs: number): OpportunityText {
  const startMs = Date.parse(opportunity.start);
  const bestMs = Date.parse(opportunity.best_at);
  return {
    opportunity,
    when: `${formatPassTime(opportunity.best_at, nowMs)} UTC`,
    countdown: startMs <= nowMs ? "now" : `in ${formatCountdown(bestMs - nowMs)}`,
    offNadir: `${opportunity.off_nadir_deg.toFixed(1)}° off nadir`,
    sun: `Sun ${Math.round(opportunity.sun_elevation_deg)}°`,
  };
}

/** Each Area of Interest in priority order, with its opportunities still to end at `nowMs`. */
export function areaRows(
  targets: Targets,
  answer: OpportunitiesAnswer | null,
  nowMs: number,
): AreaRow[] {
  const all = answer?.kind === "opportunities" ? answer.opportunities : [];
  return targets.areas.map((area) => {
    const opportunities = all
      .filter((each) => each.area_id === area.id && Date.parse(each.end) > nowMs)
      .map((each) => opportunityText(each, nowMs));
    return { area, next: opportunities[0] ?? null, opportunities };
  });
}

/** Another spacecraft that images an Area of Interest before the Active one does. */
export type EarlierOpportunity<T> = { spacecraft: T; when: string };

/**
 * The spacecraft whose next opportunity over `areaId` is sooner than the Active one's, the
 * soonest of them; null when the Active one is first, or nobody else has one.
 */
export function earlierOpportunity<T>(
  areaId: string,
  own: OpportunityText | null,
  others: readonly { spacecraft: T; answer: OpportunitiesAnswer }[],
  nowMs: number,
): EarlierOpportunity<T> | null {
  const bestMs = (each: OpportunityText) => Date.parse(each.opportunity.best_at);
  const sooner = others
    .flatMap(({ spacecraft, answer }) => {
      const next =
        answer.kind === "opportunities"
          ? answer.opportunities.find(
              (each) => each.area_id === areaId && Date.parse(each.end) > nowMs,
            )
          : undefined;
      return next ? [{ spacecraft, text: opportunityText(next, nowMs) }] : [];
    })
    .filter(({ text }) => own === null || bestMs(text) < bestMs(own))
    .toSorted((a, b) => bestMs(a.text) - bestMs(b.text));
  const [first] = sooner;
  return first ? { spacecraft: first.spacecraft, when: first.text.when } : null;
}

/** Why an Area of Interest's row has no opportunity: still predicting, or none in 7 days. */
export function noOpportunityText(answer: OpportunitiesAnswer | null): string {
  if (answer === null || answer.kind === "computing") return "Predicting…";
  if (answer.kind === "no_orbit_data") return "No orbit data";
  return "No Imaging Opportunity in the next 7 days";
}
