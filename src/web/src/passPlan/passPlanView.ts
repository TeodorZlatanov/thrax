import { openConflicts, type PassPlan, type PlannedConflict, type ServedPass } from "./passPlanApi";

const HOUR_MS = 3_600_000;

/** Hours between two marks on the timeline's axis. */
const MARK_EVERY_H = 2;

/** A stretch of the timeline, in percent of its width. */
export type Stretch = { left: number; width: number };

/** One Pass on the timeline. */
export type TimelineBar = {
  pass: ServedPass;
  /** 0 is the top; Passes in view at once stand one under the other. */
  lane: number;
  whole: Stretch;
  served: Stretch[];
  /** Its first Station conflict, which a click opens; null when it has none. */
  conflictId: string | null;
};

/** A station's Passes on the timeline. */
export type TimelineRow = { stationId: string; lanes: number; bars: TimelineBar[] };

const passKey = (spacecraft: number, passId: string) => `${spacecraft} ${passId}`;

/** Place each station's Passes on the plan's 24 hours, stations in the order of `stationIds`. */
export function timelineRows(plan: PassPlan, stationIds: readonly string[]): TimelineRow[] {
  const span = plan.untilMs - plan.atMs;
  const stretch = (startMs: number, endMs: number): Stretch => {
    const start = Math.max(startMs, plan.atMs);
    const end = Math.min(endMs, plan.untilMs);
    return { left: ((start - plan.atMs) / span) * 100, width: ((end - start) / span) * 100 };
  };
  const conflictOf = new Map<string, string>();
  for (const conflict of plan.conflicts) {
    for (const pass of conflict.passes) {
      const key = passKey(pass.spacecraft, pass.passId);
      if (!conflictOf.has(key)) conflictOf.set(key, conflict.id);
    }
  }
  return stationIds.map((stationId) => {
    const freeFrom: number[] = [];
    const bars = plan.passes
      .filter((pass) => pass.stationId === stationId && pass.aosMs < plan.untilMs)
      .map((pass): TimelineBar => {
        const free = freeFrom.findIndex((untilMs) => untilMs <= pass.aosMs);
        const lane = free === -1 ? freeFrom.length : free;
        freeFrom[lane] = pass.losMs;
        return {
          pass,
          lane,
          whole: stretch(pass.aosMs, pass.losMs),
          served: pass.served
            .filter((each) => each.startMs < plan.untilMs)
            .map((each) => stretch(each.startMs, each.endMs)),
          conflictId: conflictOf.get(passKey(pass.spacecraft, pass.passId)) ?? null,
        };
      });
    return { stationId, lanes: Math.max(1, freeFrom.length), bars };
  });
}

/** "13:26 UTC" without its zone, for a figure under a heading that names it. */
export function clockText(ms: number): string {
  return new Date(ms).toISOString().slice(11, 16);
}

/** "13:26:40", to the second, as a duration is worked out from by hand. */
export function secondsText(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19);
}

/** The axis's marks, every two whole hours. */
export function hourMarks(plan: PassPlan): { left: number; text: string }[] {
  const every = MARK_EVERY_H * HOUR_MS;
  const marks = [];
  for (let at = Math.ceil(plan.atMs / every) * every; at < plan.untilMs; at += every) {
    marks.push({
      left: ((at - plan.atMs) / (plan.untilMs - plan.atMs)) * 100,
      text: clockText(at),
    });
  }
  return marks;
}

/** How a figure differs from first to arrive: "+27", "−14", or null when it doesn't. */
export function changeText(planned: number, before: number): string | null {
  const change = Math.round((planned - before) * 10) / 10;
  if (change === 0) return null;
  return change > 0 ? `+${change}` : `−${Math.abs(change)}`;
}

/** One line of a conflict's points: what counts, and what each Pass has for it. */
export type PointsRow = { name: string; points: [number, number] };

/** A conflict's points part by part, which add up to the totals. */
export function pointsRows({ passes: [first, second] }: PlannedConflict): PointsRow[] {
  return [
    { name: "Priority", points: [first.points.priority, second.points.priority] },
    { name: "Commands and files waiting", points: [first.points.waiting, second.points.waiting] },
    {
      name: "Time without contact",
      points: [first.points.withoutContact, second.points.withoutContact],
    },
    { name: "Height and length", points: [first.points.quality, second.points.quality] },
  ];
}

/** Why a conflict isn't decided by its points; null when it is. */
export function decidedText(conflict: PlannedConflict): string | null {
  if (conflict.decidedBy === "hand") return "By hand";
  return conflict.decidedBy === "begun" ? "Begun" : null;
}

/** "23 Dec 09:12 UTC". */
function dayText(ms: number): string {
  const at = new Date(ms);
  const month = at.toLocaleString("en-GB", { month: "short", timeZone: "UTC" });
  return `${at.getUTCDate()} ${month} ${clockText(ms)} UTC`;
}

const conflictsText = (count: number) => (count === 1 ? "1 conflict" : `${count} conflicts`);

/** Which plan the stations follow, for the screen's header, and who approved it if known. */
export function planStateText({ approved }: PassPlan, approvedBy: string | null): string {
  if (approved === null) return "No approved plan · the first to arrive gets the station";
  const covered =
    approved.uncovered === 0 ? "" : ` · ${conflictsText(approved.uncovered)} not covered`;
  const by = approvedBy === null ? "" : ` by ${approvedBy}`;
  return `Approved ${dayText(approved.approvedAtMs)}${by} · until ${dayText(approved.untilMs)}${covered}`;
}

/** What approving a plan does, for its confirmation. */
export type ApprovalSummary = {
  conflicts: string;
  byHand: number;
  /** The conflicts whose station goes to another spacecraft than it does now. */
  changes: number;
  /** The spacecraft left out of a Pass that would have carried what waits on them. */
  losing: number[];
};

/** Sum up what approving `plan` does. */
export function approvalSummary(plan: PassPlan): ApprovalSummary {
  const open = openConflicts(plan);
  const losing = open.flatMap((conflict) =>
    conflict.passes.filter(
      (pass) => pass.spacecraft !== conflict.getsTheStation && pass.points.waiting > 0,
    ),
  );
  return {
    conflicts: conflictsText(open.length),
    byHand: open.filter((conflict) => conflict.decidedBy === "hand").length,
    changes: open.filter((conflict) => conflict.stands !== conflict.getsTheStation).length,
    losing: [...new Set(losing.map((pass) => pass.spacecraft))],
  };
}
