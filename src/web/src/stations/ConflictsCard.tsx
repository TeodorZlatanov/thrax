import { useEffect, useRef, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { useFleet } from "../mission/useFleet";
import { useScenarioRun } from "../mission/useScenarioRun";
import { SpacecraftName } from "../mission/SpacecraftName";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { isLost, type Poll } from "../polling/usePoll";
import { chooseSpacecraft, type StationConflict } from "./conflictsApi";
import { type ConflictSide, conflictView, type ConflictView } from "./conflictsView";
import { useWaiting } from "./useWaiting";
import "./ConflictsCard.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

/** How many conflicts show at first: a full fleet has some ninety a day. */
const SHOWN_AT_FIRST = 6;

type SideProps = {
  side: ConflictSide;
  settled: boolean;
  disabled: boolean;
  onGive: () => void;
};

function Side({ side, settled, disabled, onGive }: SideProps) {
  return (
    <div className={`conflict-side${side.getsTheStation ? " chosen" : ""}`}>
      <div className="conflict-side-head">
        <SpacecraftName spacecraft={side.spacecraft} />
        {side.getsTheStation && <span className="chip info">GETS THE STATION</span>}
      </div>
      <dl>
        <div>
          <dt>Pass</dt>
          <dd className="mono">{side.times}</dd>
        </div>
        <div>
          <dt>Max elevation</dt>
          <dd className="mono">{side.maxElevation}</dd>
        </div>
        <div>
          <dt>Duration</dt>
          <dd className="mono">{side.duration}</dd>
        </div>
        <div>
          <dt>Commands queued</dt>
          <dd className="mono">{side.commands}</dd>
        </div>
        <div>
          <dt>File Downlinks waiting</dt>
          <dd className="mono">{side.fileDownlinks}</dd>
        </div>
      </dl>
      {!settled && !side.getsTheStation && (
        <OnlyFor role="operator">
          <button type="button" className="button small" disabled={disabled} onClick={onGive}>
            Give it to {side.spacecraft.name}
          </button>
        </OnlyFor>
      )}
    </div>
  );
}

type ConflictRowProps = {
  view: ConflictView;
  disabled: boolean;
  /** Open from the start: the soonest one. */
  first: boolean;
  wanted: boolean;
  onShown: () => void;
  onChosen: () => void;
};

function ConflictRow({ view, disabled, first, wanted, onShown, onChosen }: ConflictRowProps) {
  const [open, setOpen] = useState(first);
  // Adjusting state during render, as React documents: a row asked for opens, and may be closed.
  const [openedFor, setOpenedFor] = useState(false);
  if (wanted !== openedFor) {
    setOpenedFor(wanted);
    if (wanted) setOpen(true);
  }
  const row = useRef<HTMLLIElement>(null);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);
  useEffect(() => {
    if (!wanted) return;
    row.current?.scrollIntoView({ block: "center" });
    row.current?.focus({ preventScroll: true });
    onShown();
  }, [wanted, onShown]);

  const give = (noradId: number) => {
    setConfirming(null);
    setSending(true);
    setProblem(null);
    chooseSpacecraft(view.id, noradId)
      .catch((error: unknown) => setProblem((error as Error).message))
      .finally(() => {
        setSending(false);
        onChosen();
      });
  };
  const leftOut = view.sides.find((side) => side.noradId !== confirming);
  const given = view.sides.find((side) => side.noradId === confirming);
  return (
    <li ref={row} className="conflict" tabIndex={-1}>
      <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary className="conflict-head">
          <b>{view.station}</b>
          <span className="mono">{view.overlap}</span>
          <span className="chip warning">{view.when}</span>
          <span className="muted conflict-reason">{view.reason}</span>
        </summary>
        <div className="conflict-sides">
          {view.sides.map((side) => (
            <Side
              key={side.noradId}
              side={side}
              settled={view.settled}
              disabled={disabled || sending}
              onGive={() => {
                const other = view.sides.find((each) => each.noradId !== side.noradId);
                if (other && other.costs.length > 0) setConfirming(side.noradId);
                else give(side.noradId);
              }}
            />
          ))}
        </div>
      </details>
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
      {given && leftOut && (
        <ConfirmDialog
          title={`Give ${view.station} to ${given.spacecraft.name}?`}
          confirm={`Give it to ${given.spacecraft.name}`}
          onConfirm={() => give(given.noradId)}
          onCancel={() => setConfirming(null)}
        >
          {leftOut.spacecraft.name} loses the overlap. {leftOut.costs.join(". ")}.
        </ConfirmDialog>
      )}
    </li>
  );
}

type ConflictsCardProps = {
  conflicts: Poll<StationConflict[]>;
  stations: readonly GroundStation[];
  nowMs: number;
  /** A conflict to bring into view, asked for from a Pass; `onShown` says it has been. */
  wanted: string | null;
  onShown: () => void;
  /** Ask for the conflicts again, after a choice. */
  onChosen: () => void;
  /** Open the Pass Scheduler, which plans every conflict at once. */
  onPlanAll: () => void;
};

/** S4's Station conflicts: who gets a station two spacecraft want at once, and choosing it. */
export function ConflictsCard({
  conflicts,
  stations,
  nowMs,
  wanted,
  onShown,
  onChosen,
  onPlanAll,
}: ConflictsCardProps) {
  const { spacecraft } = useFleet();
  const inScenario = useScenarioRun() !== null;
  const listed = conflicts.latest ?? [];
  const waitingOf = useWaiting(listed.length > 0, nowMs);
  const lost = isLost(conflicts);
  const [all, setAll] = useState(false);
  // One asked for from a Pass may be further down the list.
  const wantedAt = listed.findIndex((each) => each.id === wanted);
  if (!all && wantedAt >= SHOWN_AT_FIRST) setAll(true);
  const shown = all ? listed : listed.slice(0, SHOWN_AT_FIRST);
  // With one spacecraft flying, as in a Scenario run, nothing can conflict.
  if (inScenario || spacecraft.filter((each) => each.retiredAt === null).length < 2) return null;
  const nameOf = (noradId: number) =>
    spacecraft.find((each) => each.noradId === noradId) ?? {
      name: `NORAD ${noradId}`,
      colour: "white" as const,
    };
  return (
    <section
      className={`surface card station-conflicts${lost ? " greyed" : ""}`}
      aria-labelledby="station-conflicts-title"
    >
      <div className="card-head">
        <h3 id="station-conflicts-title">Station conflicts</h3>
        <span className="muted">Next 24 hours</span>
        <button type="button" className="text-link" onClick={onPlanAll}>
          Plan all
        </button>
      </div>
      {listed.length > 0 && <RoleReason role="operator" />}
      {lost && (
        <p className="station-offline" role="status">
          The Ground Station Emulator isn&apos;t responding. Retrying.
        </p>
      )}
      {conflicts.latest === null ? (
        !lost && (
          <div className="skeleton-card" aria-busy="true">
            {[0, 1].map((each) => (
              <span key={each} className="skeleton line" />
            ))}
          </div>
        )
      ) : listed.length === 0 ? (
        <p className="muted">No Station conflicts in the next 24 hours.</p>
      ) : (
        <ol className="conflict-list">
          {shown.map((conflict, index) => (
            <ConflictRow
              key={conflict.id}
              view={conflictView(conflict, {
                station:
                  stations.find((station) => station.id === conflict.stationId)?.name ??
                  conflict.stationId,
                nowMs,
                spacecraftOf: nameOf,
                waitingOf,
              })}
              disabled={lost}
              first={index === 0}
              wanted={conflict.id === wanted}
              onShown={onShown}
              onChosen={onChosen}
            />
          ))}
        </ol>
      )}
      {listed.length > SHOWN_AT_FIRST && (
        <button
          type="button"
          className="button small conflicts-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? `Show the next ${SHOWN_AT_FIRST}` : `Show all ${listed.length}`}
        </button>
      )}
    </section>
  );
}
