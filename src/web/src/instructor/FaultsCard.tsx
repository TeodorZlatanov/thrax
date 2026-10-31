import { useId, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { isLost, usePoll } from "../polling/usePoll";
import {
  clearFault,
  FAULTS_URL,
  type FaultSettings,
  injectFault,
  parseFaults,
  revealFaults,
} from "./instructorApi";
import { drawnOnset, FAULT_CHOICES, faultText, faultTimes } from "./instructorView";

const FAULTS_POLL_MS = 3_000;

/** The chosen Fault with the percentage typed for its setting, if it takes one. */
function withPercent(fault: FaultSettings, percent: number): FaultSettings {
  switch (fault.kind) {
    case "battery_cell_degraded":
      return { ...fault, capacity_lost: percent / 100 };
    case "array_string_lost":
      return { ...fault, output_lost: percent / 100 };
    case "heater_stuck":
      return fault;
  }
}

/** The default percentage of a Fault's setting, or null for one without. */
function defaultPercent(fault: FaultSettings): number | null {
  switch (fault.kind) {
    case "battery_cell_degraded":
      return Math.round(fault.capacity_lost * 100);
    case "array_string_lost":
      return Math.round(fault.output_lost * 100);
    case "heater_stuck":
      return null;
  }
}

/** Lucide eye. */
function EyeIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

type FaultsCardProps = {
  disabled: boolean;
  /** The Scenario clock now, to tell a drawn Fault still to come; null until it is read. */
  nowMs: number | null;
};

/**
 * S13's Faults card: Inject Fault, the injected Faults, each KNOWN, with Clear, and the drawn
 * Faults behind Reveal.
 */
export function FaultsCard({ disabled, nowMs }: FaultsCardProps) {
  const kindId = useId();
  const settingId = useId();
  const [changes, setChanges] = useState(0);
  // A change refreshes the list at once rather than at the next poll.
  const faults = usePoll(FAULTS_URL, FAULTS_POLL_MS, parseFaults, { refreshKey: String(changes) });
  const [choice, setChoice] = useState(0);
  const [percent, setPercent] = useState<number | null>(defaultPercent(FAULT_CHOICES[0].fault));
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const chosen = FAULT_CHOICES[choice].fault;
  const percentValid = percent === null || (percent >= 0 && percent <= 100);
  const [confirming, setConfirming] = useState(false);
  const all = faults.latest?.faults ?? [];
  const injected = all.filter((fault) => fault.source === "injected");
  const drawn = all.filter((fault) => fault.source === "drawn");
  const send = (action: () => Promise<unknown>) => {
    setSending(true);
    setProblem(null);
    action()
      .then(() => setChanges((count) => count + 1))
      .catch((error: unknown) => setProblem((error as Error).message))
      .finally(() => setSending(false));
  };
  return (
    <section
      className={`glass card instructor-card${isLost(faults) ? " greyed" : ""}`}
      aria-labelledby="faults-title"
    >
      <div className="card-head">
        <h3 id="faults-title">Faults</h3>
      </div>
      <form
        className="inject-fault"
        onSubmit={(event) => {
          event.preventDefault();
          if (!percentValid) return;
          send(() => injectFault(percent === null ? chosen : withPercent(chosen, percent)));
        }}
      >
        <label className="field-label" htmlFor={kindId}>
          Inject Fault
        </label>
        <select
          id={kindId}
          className="field-input"
          value={choice}
          onChange={(event) => {
            const next = Number(event.target.value);
            setChoice(next);
            setPercent(defaultPercent(FAULT_CHOICES[next].fault));
          }}
        >
          {FAULT_CHOICES.map((each, index) => (
            <option key={each.label} value={index}>
              {each.label}
            </option>
          ))}
        </select>
        {percent !== null && (
          <>
            <label className="field-label" htmlFor={settingId}>
              {chosen.kind === "battery_cell_degraded" ? "Capacity lost, %" : "Output lost, %"}
            </label>
            <input
              id={settingId}
              className="field-input"
              type="number"
              min={0}
              max={100}
              value={percent}
              aria-invalid={!percentValid}
              onChange={(event) => setPercent(Number(event.target.value))}
            />
          </>
        )}
        <div className="form-buttons">
          <button
            type="submit"
            className="button primary"
            disabled={disabled || sending || !percentValid}
          >
            Inject now
          </button>
          {!percentValid && <span className="muted">Between 0 and 100</span>}
        </div>
      </form>
      {injected.length > 0 && (
        <table className="fault-rows">
          <tbody>
            {injected.map((fault) => (
              <tr key={fault.id}>
                <td>
                  {faultText(fault.fault)}
                  <span className="muted mono"> · {faultTimes(fault)}</span>
                </td>
                <td>
                  <span className="chip known">KNOWN</span>
                </td>
                <td>
                  {fault.cleared_at === null && (
                    <button
                      type="button"
                      className="button small"
                      disabled={disabled || sending}
                      onClick={() => send(() => clearFault(fault.id))}
                    >
                      Clear
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="reveal">
        {faults.latest?.revealed ? (
          drawn.length === 0 ? (
            <p className="muted">The Scenario draws no Fault.</p>
          ) : (
            <table className="fault-rows">
              <tbody>
                {drawn.map((fault) => {
                  const onset = drawnOnset(fault, nowMs ?? 0);
                  return (
                    <tr key={fault.id}>
                      <td>
                        {faultText(fault.fault)}
                        <span className="muted mono"> · {onset.at}</span>
                        {onset.yet && <span className="muted"> · not yet</span>}
                      </td>
                      <td>
                        <span className="chip revealed-early">REVEALED EARLY</span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )
        ) : (
          <button
            type="button"
            className="button reveal-button"
            disabled={disabled || sending || faults.latest === null}
            onClick={() => setConfirming(true)}
          >
            <EyeIcon />
            Reveal
          </button>
        )}
      </div>
      {problem && (
        <p className="instructor-problem" role="alert">
          {problem}
        </p>
      )}
      {confirming && (
        <ConfirmDialog
          title="Reveal the drawn Faults?"
          confirm="Reveal"
          onCancel={() => setConfirming(false)}
          onConfirm={() => {
            setConfirming(false);
            send(revealFaults);
          }}
        >
          Revealing now is recorded in the debrief.
        </ConfirmDialog>
      )}
    </section>
  );
}
