import { useState } from "react";

import type { ActiveAlarms } from "../alarms/useAlarms";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import type { Spacecraft } from "../mission/fleetApi";
import { spacecraftAddresses } from "../mission/missionAddresses";
import { SpacecraftName } from "../mission/SpacecraftName";
import { flyingOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { useScenarioRun } from "../mission/useScenarioRun";
import { type GroundStation, parseElementSet } from "../orbit/flightDynamicsApi";
import { isLost, usePoll } from "../polling/usePoll";
import { usePollEach } from "../polling/usePollEach";
import { useActiveRuns } from "../procedures/useActiveRuns";
import { AddSpacecraftDialog } from "./AddSpacecraftDialog";
import {
  AUTOMATIC_PASSES_URL,
  type AutomaticPassLine,
  type AutomaticPassState,
  automaticPassLine,
  parseAutomaticPasses,
} from "./automaticPasses";
import { MOST_FLYING, retireSpacecraft, switchAutomaticPasses } from "./fleetChanges";
import { alarmsText, modeTone, type SpacecraftStatus, useFleetStatus } from "./fleetStatus";
import { type StartStep, useStartSteps } from "./startSteps";
import { useWatchdogs, type WatchdogLine, watchdogLine } from "./watchdog";
import "./SpacecraftScreen.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

const ELEMENT_SET_POLL_MS = 60_000;
const AUTOMATIC_PASSES_POLL_MS = 30_000;

/** Lucide satellite: the rail's icon for this screen. */
export function SatelliteIcon() {
  return (
    <>
      <path d="m13.5 6.5-3.148-3.148a1.205 1.205 0 0 0-1.704 0L6.352 5.648a1.205 1.205 0 0 0 0 1.704L9.5 10.5" />
      <path d="M16.5 7.5 19 5" />
      <path d="m17.5 10.5 3.148 3.148a1.205 1.205 0 0 1 0 1.704l-2.296 2.296a1.205 1.205 0 0 1-1.704 0L13.5 14.5" />
      <path d="M9 21a6 6 0 0 0-6-6" />
      <path d="M9.352 10.648a1.205 1.205 0 0 0 0 1.704l2.296 2.296a1.205 1.205 0 0 0 1.704 0l4.296-4.296a1.205 1.205 0 0 0 0-1.704l-2.296-2.296a1.205 1.205 0 0 0-1.704 0z" />
    </>
  );
}

function Steps({ steps }: { steps: readonly StartStep[] }) {
  return (
    <ul className="start-steps" aria-label="Getting ready">
      {steps.map((step) => (
        <li key={step.name} className={step.state}>
          <span className="step-mark" aria-hidden="true">
            {step.state === "ready" ? "✓" : step.state === "failed" ? "!" : "…"}
          </span>
          {step.name}
          <span className="visually-hidden">: {step.state}</span>
          {step.state === "failed" && (
            <span className="field-problem">{step.problem}. Thrax keeps trying.</span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** The line under the switch, its time in the mono face as every time on screen is. */
function LineText({ line }: { line: AutomaticPassLine }) {
  if (line.kind === "text") return line.text;
  return (
    <>
      Last Automatic Pass · {line.station} <span className="mono">{line.time} UTC</span> ·{" "}
      {line.ended}
    </>
  );
}

/** The Watchdog row's value; a dash until ops has answered for the spacecraft. */
function WatchdogText({ line }: { line: WatchdogLine | null }) {
  if (line === null) return "—";
  if (line.kind === "text") return line.text;
  return (
    <>
      Runs out in <span className="mono unbroken">{line.left}</span> ·{" "}
      <span className="mono unbroken">{line.at}</span>
    </>
  );
}

function AutomaticPasses({
  spacecraft,
  state,
  disabled,
  onSaved,
}: {
  spacecraft: Spacecraft;
  state: AutomaticPassState | undefined;
  disabled: boolean;
  onSaved: () => void;
}) {
  const [wanted, setWanted] = useState<boolean | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [wasDisabled, setWasDisabled] = useState(disabled);
  // Adjusting state during render: Flight Dynamics back after an outage makes a reason stale.
  if (wasDisabled !== disabled) {
    setWasDisabled(disabled);
    if (!disabled) setProblem(null);
  }
  // Adjusting state during render: once the fleet shows the setting saved, it is the fleet's again.
  if (wanted !== null && wanted === spacecraft.automaticPasses) setWanted(null);
  const on = wanted ?? spacecraft.automaticPasses;
  const turn = (to: boolean) => {
    setWanted(to);
    setProblem(null);
    switchAutomaticPasses(spacecraft.noradId, to)
      .then(onSaved)
      .catch((error: unknown) => {
        setWanted(null);
        setProblem((error as Error).message);
      });
  };
  const line = automaticPassLine(state, on);
  const lineId = `automatic-pass-${spacecraft.noradId}`;
  return (
    <div className="automatic-passes">
      <OnlyFor role="operator">
        <label>
          Automatic Passes
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={on}
              disabled={disabled}
              aria-label={`Automatic Passes for ${spacecraft.name}`}
              aria-describedby={line ? lineId : undefined}
              onChange={(event) => turn(event.target.checked)}
            />
            <span aria-hidden="true" />
          </span>
        </label>
      </OnlyFor>
      <p className="automatic-pass-line" id={lineId}>
        {line && <LineText line={line} />}
      </p>
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}

type SpacecraftCardProps = {
  spacecraft: Spacecraft;
  orbit: string;
  status: SpacecraftStatus | undefined;
  /** Undefined until every service has been asked once. */
  steps: readonly StartStep[] | undefined;
  active: boolean;
  /** Why it can't be retired now; null when it can. */
  retireBlocked: string | null;
  disabled: boolean;
  automaticPass: AutomaticPassState | undefined;
  watchdog: WatchdogLine | null;
  onOpen: () => void;
  onRetire: () => void;
  onFleetChanged: () => void;
};

function SpacecraftCard({
  spacecraft,
  orbit,
  status,
  steps,
  active,
  retireBlocked,
  disabled,
  automaticPass,
  watchdog,
  onOpen,
  onRetire,
  onFleetChanged,
}: SpacecraftCardProps) {
  const nameId = `spacecraft-${spacecraft.noradId}`;
  const missing = steps?.filter((step) => step.state !== "ready") ?? [];
  // Adjusting state during render, as React documents: one that has been ready stays workable.
  const [wasReady, setWasReady] = useState(false);
  if (!wasReady && steps && missing.length === 0) setWasReady(true);
  return (
    <article className="surface card spacecraft-card" aria-labelledby={nameId}>
      <div className="card-head">
        <h2 id={nameId}>
          <SpacecraftName spacecraft={spacecraft} />
        </h2>
        {active && <span className="chip info">ACTIVE</span>}
      </div>
      <p className="spacecraft-card-model">
        {spacecraft.model} · NORAD {spacecraft.noradId} (shadowed)
        {!spacecraft.hasImager && " · no imager"}
      </p>
      {steps === undefined && !wasReady ? (
        <div className="skeleton-card" aria-busy="true">
          {[0, 1, 2, 3].map((line) => (
            <span key={line} className="skeleton line" />
          ))}
        </div>
      ) : wasReady ? (
        <dl className="spacecraft-values">
          <div>
            <dt>Orbit</dt>
            <dd className="mono">{orbit}</dd>
          </div>
          <div>
            <dt>Mode</dt>
            <dd>
              {status?.mode ? (
                <span className={`chip ${modeTone(status.mode)}`}>{status.mode}</span>
              ) : (
                <span className="muted">No Telemetry yet</span>
              )}
            </dd>
          </div>
          <div>
            <dt>Battery</dt>
            <dd className="mono">{status?.battery ?? "—"}</dd>
          </div>
          <div>
            <dt>Next Pass</dt>
            <dd className="mono">{status?.nextPass}</dd>
          </div>
          <div>
            <dt>Alarms</dt>
            <dd>{alarmsText(status?.alarms ?? null)}</dd>
          </div>
          <div>
            <dt>Watchdog</dt>
            <dd className={watchdog?.tone === "warning" ? "warning-text" : undefined}>
              <WatchdogText line={watchdog} />
            </dd>
          </div>
        </dl>
      ) : (
        <Steps steps={steps ?? []} />
      )}
      {wasReady && missing.length > 0 && (
        <p className="fleet-retrying" role="status">
          Not responding: {missing.map((step) => step.name).join(", ")}. Retrying.
        </p>
      )}
      <div className="form-buttons">
        <button type="button" className="button" disabled={!wasReady} onClick={onOpen}>
          {active ? "Open Mission Overview" : `Work with ${spacecraft.name}`}
        </button>
        {spacecraft.canRetire && (
          <OnlyFor role="operator">
            <button
              type="button"
              className="button"
              disabled={disabled || retireBlocked !== null}
              title={retireBlocked ?? undefined}
              onClick={onRetire}
            >
              Retire
            </button>
          </OnlyFor>
        )}
      </div>
      {spacecraft.canRetire && retireBlocked && <p className="action-reason">{retireBlocked}</p>}
      <AutomaticPasses
        spacecraft={spacecraft}
        state={automaticPass}
        disabled={disabled}
        onSaved={onFleetChanged}
      />
    </article>
  );
}

type SpacecraftScreenProps = {
  alarms: ActiveAlarms;
  nowMs: number;
  stations: readonly GroundStation[];
  /** Open the Logbook on one spacecraft's entries, by its mission. */
  onOpenLogbook: (mission: string) => void;
  onOpenOverview: () => void;
};

/** The Spacecraft screen (S17): the fleet, adding a spacecraft to it, and retiring one. */
export function SpacecraftScreen({
  alarms,
  nowMs,
  stations,
  onOpenLogbook,
  onOpenOverview,
}: SpacecraftScreenProps) {
  const fleet = useFleet();
  const active = useMissionAddresses().spacecraft.noradId;
  const inScenario = useScenarioRun() !== null;
  const flying = flyingOf(fleet);
  const retired = fleet.spacecraft.filter((each) => each.retiredAt !== null);
  const statuses = useFleetStatus(flying, alarms, stations, nowMs);
  const steps = useStartSteps(flying);
  const runs = useActiveRuns(flying);
  const orbits = usePollEach(
    flying.map((each) => ({
      key: String(each.noradId),
      url: `${spacecraftAddresses(each).flightDynamics}/element-set`,
    })),
    ELEMENT_SET_POLL_MS,
    parseElementSet,
    { partial: true },
  );
  // A spacecraft just added, or a switch just turned, is asked about again at once.
  const automaticPasses = usePoll(
    AUTOMATIC_PASSES_URL,
    AUTOMATIC_PASSES_POLL_MS,
    parseAutomaticPasses,
    {
      refreshKey: flying.map((each) => `${each.noradId}:${each.automaticPasses}`).join(),
    },
  );
  const automaticPassOf = (mission: string): AutomaticPassState | undefined =>
    isLost(automaticPasses) ? { known: false, last: null } : automaticPasses.latest?.get(mission);
  const watchdogOf = useWatchdogs(true, flying.map((each) => each.noradId).join());
  const [adding, setAdding] = useState(false);
  const [retiring, setRetiring] = useState<Spacecraft | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const full = flying.length >= MOST_FLYING;

  const orbitText = (noradId: number) => {
    const found = orbits.latest?.find((each) => each.key === String(noradId))?.answer;
    if (found?.kind !== "element_set") return "—";
    const { mean_altitude_km: altitude, inclination_deg: inclination, age_hours: age } = found;
    return `${Math.round(altitude)} km · ${inclination.toFixed(1)}° · ${age.toFixed(1)} h old`;
  };
  const retireBlocked = (noradId: number) => {
    if (inScenario) return "End the Scenario run first.";
    const going = runs.find((each) => each.spacecraft.noradId === noradId);
    return going ? `End its Procedure first: ${going.run.title}.` : null;
  };
  const retire = (spacecraft: Spacecraft) => {
    setRetiring(null);
    setProblem(null);
    retireSpacecraft(spacecraft.noradId)
      .then(fleet.refresh)
      .catch((error: unknown) => setProblem((error as Error).message));
  };

  return (
    <section className="screen spacecraft-screen" aria-labelledby="spacecraft-title">
      <header className="screen-head">
        <div>
          <h1 id="spacecraft-title">Spacecraft</h1>
          <p className="screen-line">
            {flying.length} flying of {MOST_FLYING} at most
            {retired.length > 0 && ` · ${retired.length} retired`}
          </p>
        </div>
        <div className="actions">
          {full && (
            <span className="muted">{MOST_FLYING} spacecraft are flying. Retire one first.</span>
          )}
          <OnlyFor role="operator">
            <button
              type="button"
              className="button primary"
              disabled={full || fleet.lost}
              onClick={() => setAdding(true)}
            >
              Add spacecraft
            </button>
          </OnlyFor>
        </div>
      </header>
      <RoleReason role="operator" />
      {fleet.lost && (
        <p className="fleet-retrying" role="status">
          Flight Dynamics isn&apos;t responding. Retrying.
        </p>
      )}
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
      <div className={`spacecraft-grid${fleet.lost ? " greyed" : ""}`}>
        {flying.map((each) => (
          <SpacecraftCard
            key={each.noradId}
            spacecraft={each}
            orbit={orbitText(each.noradId)}
            status={statuses.get(each.noradId)}
            steps={steps.get(each.noradId)}
            active={each.noradId === active}
            retireBlocked={retireBlocked(each.noradId)}
            disabled={fleet.lost}
            automaticPass={automaticPassOf(each.mission)}
            watchdog={watchdogLine(
              watchdogOf(each.mission),
              statuses.get(each.noradId)?.mode ?? null,
              nowMs,
            )}
            onFleetChanged={fleet.refresh}
            onOpen={() => {
              onOpenOverview();
              if (each.noradId !== active) fleet.activate(each.noradId);
            }}
            onRetire={() => setRetiring(each)}
          />
        ))}
      </div>
      {retired.length > 0 && (
        <details className="surface card retired-spacecraft">
          <summary>Retired ({retired.length})</summary>
          <ul>
            {retired.map((each) => (
              <li key={each.noradId}>
                <b>{each.name}</b>
                <span className="muted">
                  {each.model} · NORAD {each.noradId} · retired {each.retiredAt?.slice(0, 10)}
                </span>
                <button
                  type="button"
                  className="text-link"
                  onClick={() => onOpenLogbook(each.mission)}
                >
                  Open Logbook
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {adding && (
        <AddSpacecraftDialog
          fleet={fleet.spacecraft}
          onClose={() => setAdding(false)}
          onAdded={() => {
            setAdding(false);
            fleet.refresh();
          }}
        />
      )}
      {retiring && (
        <ConfirmDialog
          title={`Retire ${retiring.name}?`}
          confirm={`Retire ${retiring.name}`}
          typed={retiring.name}
          onCancel={() => setRetiring(null)}
          onConfirm={() => retire(retiring)}
        >
          It stops flying for good, and NORAD {retiring.noradId} can&apos;t be added again. Its
          Logbook, Anomalies and archive are kept.
        </ConfirmDialog>
      )}
    </section>
  );
}
