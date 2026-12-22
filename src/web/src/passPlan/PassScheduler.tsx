import { Fragment, useEffect, useRef, useState } from "react";

import { Select } from "../controls/Select";
import type { SpacecraftIdentity } from "../mission/fleetApi";
import { SpacecraftName } from "../mission/SpacecraftName";
import { useFleet } from "../mission/useFleet";
import { useScenarioRun } from "../mission/useScenarioRun";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { isLost, usePoll } from "../polling/usePoll";
import { setPriority } from "../spacecraft/fleetChanges";
import {
  parsePassPlan,
  PASS_PLAN_URL,
  type PassPlan,
  type PlannedConflict,
  type PlannedSpacecraft,
  PRIORITIES,
  type Priority,
} from "./passPlanApi";
import { changeText, clockText, decidedText, pointsRows, secondsText } from "./passPlanView";
import { PlanTimeline } from "./PlanTimeline";
import "./PassScheduler.css";

const PLAN_POLL_MS = 30_000;

const PRIORITY_OPTIONS = PRIORITIES.map((value) => ({
  value,
  label: value[0] + value.slice(1).toLowerCase(),
}));

type Named = Pick<SpacecraftIdentity, "name" | "colour">;
type SpacecraftOf = (noradId: number) => Named;

/** A figure by the plan, and when it differs from first to arrive, by how much and from what. */
function Compared({ planned, before, unit }: { planned: number; before: number; unit: string }) {
  const change = changeText(planned, before);
  return (
    <td className="mono">
      {planned}
      {unit}
      {change && (
        <span className="plan-change">
          <b>{change}</b>{" "}
          <span className="muted">
            from {before}
            {unit}
          </span>
        </span>
      )}
    </td>
  );
}

function FleetCard({
  plan,
  spacecraftOf,
  priorityOf,
  onPriority,
}: {
  plan: PassPlan;
  spacecraftOf: SpacecraftOf;
  priorityOf: (each: PlannedSpacecraft) => Priority;
  onPriority: (noradId: number, priority: Priority) => void;
}) {
  return (
    <section className="surface card" aria-labelledby="plan-fleet-title">
      <div className="card-head">
        <h3 id="plan-fleet-title">What each spacecraft gets</h3>
        <span className="muted">By the plan, and how it differs from first to arrive</span>
      </div>
      <table className="plan-table">
        <thead>
          <tr>
            <th scope="col">Spacecraft</th>
            <th scope="col">Priority</th>
            <th scope="col">Passes</th>
            <th scope="col">Contact</th>
            <th scope="col">Longest without contact</th>
          </tr>
        </thead>
        <tbody>
          {plan.spacecraft.map((each) => {
            const named = spacecraftOf(each.spacecraft);
            return (
              <tr key={each.spacecraft}>
                <th scope="row">
                  <SpacecraftName spacecraft={named} />
                  {!each.waitingKnown && <span className="muted"> · Waiting not known</span>}
                </th>
                <td>
                  <Select
                    label={`Priority of ${named.name}`}
                    labelDisplay="hidden"
                    value={priorityOf(each)}
                    options={PRIORITY_OPTIONS}
                    onChange={(priority) => onPriority(each.spacecraft, priority)}
                  />
                </td>
                <Compared
                  planned={each.planned.passes}
                  before={each.firstToArrive.passes}
                  unit=""
                />
                <Compared
                  planned={each.planned.minutes}
                  before={each.firstToArrive.minutes}
                  unit=" min"
                />
                <Compared
                  planned={each.planned.longestGapH}
                  before={each.firstToArrive.longestGapH}
                  unit=" h"
                />
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

function PointsTable({
  conflict,
  spacecraftOf,
}: {
  conflict: PlannedConflict;
  spacecraftOf: SpacecraftOf;
}) {
  const [first, second] = conflict.passes;
  return (
    <table className="plan-points">
      <thead>
        <tr>
          <th scope="col">Points</th>
          {conflict.passes.map((pass) => (
            <th key={pass.spacecraft} scope="col">
              <SpacecraftName spacecraft={spacecraftOf(pass.spacecraft)} />
              <span className="mono plan-pass-facts">
                {secondsText(pass.aosMs)} to {secondsText(pass.losMs)} ·{" "}
                {pass.maxElevationDeg.toFixed(1)}°
              </span>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {pointsRows(conflict).map((row) => (
          <tr key={row.name}>
            <th scope="row">{row.name}</th>
            <td className="mono">{row.points[0]}</td>
            <td className="mono">{row.points[1]}</td>
          </tr>
        ))}
        <tr className="plan-total">
          <th scope="row">Total</th>
          <td className="mono">{first.points.total}</td>
          <td className="mono">{second.points.total}</td>
        </tr>
      </tbody>
    </table>
  );
}

function ConflictsTable({
  plan,
  stationName,
  spacecraftOf,
  open,
  wanted,
  onToggle,
}: {
  plan: PassPlan;
  stationName: (id: string) => string;
  spacecraftOf: SpacecraftOf;
  open: string | null;
  /** The conflict to bring into view, and a count that grows with each time it is asked for. */
  wanted: { id: string; times: number } | null;
  onToggle: (id: string) => void;
}) {
  const wantedRow = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (wanted === null) return;
    wantedRow.current?.scrollIntoView?.({ block: "center" });
    wantedRow.current?.focus({ preventScroll: true });
  }, [wanted]);
  return (
    <section className="surface card" aria-labelledby="plan-conflicts-title">
      <div className="card-head">
        <h3 id="plan-conflicts-title">Station conflicts</h3>
        <span className="muted">
          {plan.conflicts.length} · times in UTC · open one to see its points
        </span>
      </div>
      <div className="plan-conflicts">
        <table className="plan-table">
          <thead>
            <tr>
              <th scope="col">Overlap</th>
              <th scope="col">Station</th>
              <th scope="col">Gets the station</th>
              <th scope="col">Points</th>
              <th scope="col">Left out</th>
              <th scope="col">Points</th>
              <th scope="col">
                <span className="visually-hidden">Decided</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {plan.conflicts.map((conflict) => {
              const [first, second] = conflict.passes;
              const wins = first.spacecraft === conflict.getsTheStation ? first : second;
              const loses = wins === first ? second : first;
              const isOpen = conflict.id === open;
              const decided = decidedText(conflict);
              return (
                <Fragment key={conflict.id}>
                  <tr>
                    <td>
                      <button
                        ref={conflict.id === wanted?.id ? wantedRow : undefined}
                        type="button"
                        className="text-link mono"
                        aria-expanded={isOpen}
                        aria-label={`${clockText(conflict.startMs)} to ${clockText(conflict.endMs)} UTC at ${stationName(conflict.stationId)}: points`}
                        onClick={() => onToggle(conflict.id)}
                      >
                        <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span>{" "}
                        {clockText(conflict.startMs)} to {clockText(conflict.endMs)}
                      </button>
                    </td>
                    <td>{stationName(conflict.stationId)}</td>
                    <td>
                      <SpacecraftName spacecraft={spacecraftOf(wins.spacecraft)} />
                    </td>
                    <td className="mono">{wins.points.total}</td>
                    <td className="muted">
                      <SpacecraftName spacecraft={spacecraftOf(loses.spacecraft)} />
                    </td>
                    <td className="mono muted">{loses.points.total}</td>
                    <td>{decided && <span className="chip">{decided}</span>}</td>
                  </tr>
                  {isOpen && (
                    <tr className="plan-points-row">
                      <td colSpan={7}>
                        <PointsTable conflict={conflict} spacecraftOf={spacecraftOf} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** The Pass Scheduler screen (S19): who would get each station over the next 24 hours, and why. */
export function PassScheduler({ stations }: { stations: readonly GroundStation[] }) {
  const { spacecraft, refresh } = useFleet();
  const inScenario = useScenarioRun() !== null;
  const [saved, setSaved] = useState(0);
  const poll = usePoll(PASS_PLAN_URL, PLAN_POLL_MS, parsePassPlan, { refreshKey: String(saved) });
  const [wanted, setWanted] = useState<ReadonlyMap<number, Priority>>(new Map());
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [shown, setShown] = useState<{ id: string; times: number } | null>(null);
  const answer = poll.latest;
  const plan = answer?.kind === "plan" ? answer : null;
  const lost = isLost(poll);
  // Adjusting state during render: once the plan has a priority as it was set, the plan's stands.
  const settled = plan?.spacecraft.filter((each) => wanted.get(each.spacecraft) === each.priority);
  if (settled && settled.length > 0) {
    const left = new Map(wanted);
    for (const each of settled) left.delete(each.spacecraft);
    setWanted(left);
  }

  const spacecraftOf: SpacecraftOf = (noradId) =>
    spacecraft.find((each) => each.noradId === noradId) ?? {
      name: `NORAD ${noradId}`,
      colour: "white",
    };
  const prioritise = (noradId: number, priority: Priority) => {
    setProblem(null);
    setWanted((before) => new Map(before).set(noradId, priority));
    setPriority(noradId, priority)
      .then(() => {
        setSaved((times) => times + 1);
        refresh();
      })
      .catch((error: unknown) => {
        setWanted((before) => {
          const left = new Map(before);
          left.delete(noradId);
          return left;
        });
        setProblem((error as Error).message);
      });
  };

  return (
    <section
      className={`screen pass-scheduler${lost ? " greyed" : ""}`}
      aria-labelledby="pass-scheduler-title"
    >
      <header className="screen-head">
        <div>
          <h1 id="pass-scheduler-title">Pass Scheduler</h1>
          <p className="screen-line">
            Proposal only · a station still goes to the first to arrive, or to your choice on Ground
            Stations
          </p>
        </div>
        <NotesButton screen="pass-scheduler" className="screen-notes-button" />
      </header>
      {inScenario && <p className="muted">This plans the Live Mission, not the Scenario run.</p>}
      {lost && (
        <p className="warning-text" role="status">
          The Pass plan can&apos;t be read. Retrying.
        </p>
      )}
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
      {answer === null && !lost && (
        <div className="surface card skeleton-card" aria-busy="true">
          {[0, 1, 2, 3, 4].map((line) => (
            <span key={line} className="skeleton line" />
          ))}
        </div>
      )}
      {answer?.kind === "computing" && (
        <p className="surface card" role="status">
          Waiting for the predicted Passes of{" "}
          {answer.waitingFor.map((noradId) => spacecraftOf(noradId).name).join(", ")}.
        </p>
      )}
      {plan && (
        <>
          <FleetCard
            plan={plan}
            spacecraftOf={spacecraftOf}
            priorityOf={(each) => wanted.get(each.spacecraft) ?? each.priority}
            onPriority={prioritise}
          />
          <PlanTimeline
            plan={plan}
            stations={stations}
            spacecraftOf={spacecraftOf}
            onOpenConflict={(id) => {
              setOpen(id);
              setShown((before) => ({ id, times: (before?.times ?? 0) + 1 }));
            }}
          />
          {plan.conflicts.length === 0 ? (
            <p className="surface card muted">
              No Station conflicts in the next 24 hours. Nothing to plan.
            </p>
          ) : (
            <ConflictsTable
              plan={plan}
              stationName={(id) => stations.find((each) => each.id === id)?.name ?? id}
              spacecraftOf={spacecraftOf}
              open={open}
              wanted={shown}
              onToggle={(id) => setOpen(open === id ? null : id)}
            />
          )}
        </>
      )}
    </section>
  );
}
