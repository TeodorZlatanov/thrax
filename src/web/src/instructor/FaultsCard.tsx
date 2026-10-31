import { useId, useState } from "react";

import { isLost, usePoll } from "../polling/usePoll";
import {
  clearFault,
  FAULTS_URL,
  type FaultSettings,
  injectFault,
  parseFaults,
} from "./instructorApi";
import { FAULT_CHOICES, faultText, faultTimes } from "./instructorView";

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

/** S13's Faults card: Inject Fault, and the injected Faults, each KNOWN, with Clear. */
export function FaultsCard({ disabled }: { disabled: boolean }) {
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
  const injected = (faults.latest ?? []).filter((fault) => fault.source === "injected");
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
      {problem && (
        <p className="instructor-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
