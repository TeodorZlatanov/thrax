import type { SpacecraftIdentity } from "../mission/fleetApi";
import { formatCountdown, formatDuration, formatPassTime } from "../passes/passTimes";
import type { ConflictingPass, StationConflict } from "./conflictsApi";

const SOON_MS = 3 * 3_600_000;

/** What a spacecraft has waiting to go up or come down; null while it isn't known. */
export type Waiting = {
  /** The Commands in its next-pass queue. */
  commands: number | null;
  fileDownlinks: number | null;
  /** The Pass its queue goes up in, by id. */
  nextPassId: string | null;
};

/** One side of a Station conflict in words. */
export type ConflictSide = {
  noradId: number;
  spacecraft: Pick<SpacecraftIdentity, "name" | "colour">;
  passId: string;
  /** "18:45:32 to 18:54:32". */
  times: string;
  maxElevation: string;
  duration: string;
  commands: string;
  fileDownlinks: string;
  getsTheStation: boolean;
  /** Why leaving it out would cost something; empty when it wouldn't. */
  costs: string[];
};

/** A Station conflict as S4 lists it. */
export type ConflictView = {
  id: string;
  station: string;
  /** "18:47:33 · for 4:57". */
  overlap: string;
  /** "in 8:12:40", or "now". */
  when: string;
  /** Why the station goes where it does. */
  reason: string;
  sides: [ConflictSide, ConflictSide];
  settled: boolean;
};

const count = (known: number | null) => (known === null ? "not known" : String(known));

/** The queued Commands, and when they go up in an earlier Pass than this one. */
function commandsText({ commands, nextPassId }: Waiting, passId: string): string {
  return commands !== null && commands > 0 && nextPassId !== passId
    ? `${commands}, for an earlier Pass`
    : count(commands);
}

/** What the spacecraft loses when the station goes to the other one. */
function costsOf(pass: ConflictingPass, waiting: Waiting): string[] {
  const costs = [];
  if (waiting.nextPassId === pass.passId && waiting.commands !== null && waiting.commands > 0) {
    costs.push(
      waiting.commands === 1
        ? "1 Command waits for this Pass"
        : `${waiting.commands} Commands wait for this Pass`,
    );
  }
  if (pass.nextAos === null) costs.push("No later Pass is predicted");
  else if (Date.parse(pass.nextAos) - Date.parse(pass.los) > SOON_MS) {
    costs.push("Its next Pass is over 3 hours later");
  }
  return costs;
}

/** The conflict in words; `spacecraftOf` names a spacecraft by its catalogue number. */
export function conflictView(
  conflict: StationConflict,
  {
    station,
    nowMs,
    spacecraftOf,
    waitingOf,
  }: {
    station: string;
    nowMs: number;
    spacecraftOf: (noradId: number) => Pick<SpacecraftIdentity, "name" | "colour">;
    waitingOf: (noradId: number) => Waiting;
  },
): ConflictView {
  const startMs = Date.parse(conflict.overlapStart);
  const begun = conflict.settled || nowMs >= startMs;
  const side = (pass: ConflictingPass): ConflictSide => {
    const waiting = waitingOf(pass.spacecraft);
    const aosMs = Date.parse(pass.aos);
    return {
      noradId: pass.spacecraft,
      spacecraft: spacecraftOf(pass.spacecraft),
      passId: pass.passId,
      times: `${formatPassTime(pass.aos, nowMs)} to ${formatPassTime(pass.los, aosMs)}`,
      maxElevation: `${pass.maxElevationDeg.toFixed(1)}°`,
      duration: formatDuration((Date.parse(pass.los) - aosMs) / 1000),
      commands: commandsText(waiting, pass.passId),
      fileDownlinks: count(waiting.fileDownlinks),
      getsTheStation: pass.spacecraft === conflict.getsTheStation,
      costs: costsOf(pass, waiting),
    };
  };
  const winner = conflict.passes.find((pass) => pass.spacecraft === conflict.getsTheStation);
  const name = spacecraftOf(conflict.getsTheStation).name;
  let reason = `${name} keeps the station: its Pass begins first`;
  if (conflict.fromPlan) reason = `The approved plan gives the station to ${name}`;
  else if (conflict.chosenAt !== null) reason = `You gave the station to ${name}`;
  if (begun && winner) {
    reason = `${name} has the station until ${formatPassTime(winner.los, nowMs)} UTC`;
  }
  return {
    id: conflict.id,
    station,
    overlap: `${formatPassTime(conflict.overlapStart, nowMs)} UTC · for ${formatDuration(
      (Date.parse(conflict.overlapEnd) - startMs) / 1000,
    )}`,
    when: begun ? "now" : `in ${formatCountdown(startMs - nowMs)}`,
    reason,
    sides: [side(conflict.passes[0]), side(conflict.passes[1])],
    settled: begun,
  };
}

/** The conflict a Pass is part of, by the spacecraft and the Pass's id; null when none. */
export function conflictOf(
  conflicts: readonly StationConflict[],
  noradId: number,
  passId: string,
): StationConflict | null {
  return (
    conflicts.find((conflict) =>
      conflict.passes.some((pass) => pass.spacecraft === noradId && pass.passId === passId),
    ) ?? null
  );
}
