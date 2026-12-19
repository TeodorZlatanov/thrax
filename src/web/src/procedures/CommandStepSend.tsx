import { useState } from "react";

import { ArgumentField } from "../commanding/ArgumentField";
import { StageChip } from "../commanding/Commanding";
import {
  type Confirmation,
  confirmationFor,
  formProblems,
  withProblem,
} from "../commanding/commandForm";
import { issueCommand, type LibraryCommand, releaseCommand } from "../commanding/commandingApi";
import type { HistoryRow } from "../commanding/commandingView";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { type CommandStep, recordStepCommand, type Run } from "./proceduresApi";
import { stepValues } from "./proceduresView";

type CommandStepSendProps = {
  step: CommandStep;
  run: Run;
  index: number;
  /** The Command library, null until Yamcs has answered. */
  library: readonly LibraryCommand[] | null;
  /** Why Send can't go now, as S5 says it: outside contact, "Waits for AOS · PLANA in 1:23:45". */
  sendBlocked: string | null;
  lost: boolean;
  onChanged: (run: Run) => void;
};

/**
 * A Command step's Send: the arguments the Procedure leaves open, filled in with S5's fields and
 * checks, and S5's confirmation for a risky Command. The Command goes up through Yamcs as from
 * S5, and its id goes to ops at once, so a reload shows the Command instead of a second Send.
 */
export function CommandStepSend({
  step,
  run,
  index,
  library,
  sendBlocked,
  lost,
  onChanged,
}: CommandStepSendProps) {
  const addresses = useMissionAddresses();
  const command = library?.find((each) => each.name === step.name) ?? null;
  const [values, setValues] = useState(() => stepValues(step));
  const [shown, setShown] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState<Confirmation | null>(null);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  // A Command sent whose id ops hasn't recorded yet: trying again records it, never resends it.
  const [unrecorded, setUnrecorded] = useState<string | null>(null);
  if (command === null) {
    return <p className="muted">Reading the Command library from Yamcs.</p>;
  }
  const open = command.arguments.filter((argument) => step.args[argument.name] === null);

  const send = async () => {
    setConfirming(null);
    setSending(true);
    setProblem(null);
    let id = unrecorded;
    try {
      if (id === null) {
        // Every Command waits in the next-pass queue first; Send releases its own at once.
        id = await issueCommand(addresses, command, values);
        await releaseCommand(addresses, id, "accept");
      }
      onChanged(await recordStepCommand(addresses, run, index, id));
      setUnrecorded(null);
    } catch (error) {
      setUnrecorded(id);
      const reason = error instanceof Error ? error.message : "Yamcs refused the Command.";
      setProblem(id === null ? reason : `Sent, but the step didn't record it: ${reason}`);
    } finally {
      setSending(false);
    }
  };
  const submit = () => {
    const problems = formProblems(command, values);
    setShown(problems);
    if (Object.keys(problems).length > 0) return;
    const confirmation = confirmationFor(command, values, "send");
    if (confirmation && unrecorded === null) setConfirming(confirmation);
    else void send();
  };

  return (
    <div className="command-step-send">
      {open.length > 0 && (
        <div className="command-fields">
          {open.map((argument) => (
            <ArgumentField
              key={argument.name}
              argument={argument}
              value={values[argument.name] ?? ""}
              problem={shown[argument.name] ?? null}
              onChange={(value) => {
                setValues((previous) => ({ ...previous, [argument.name]: value }));
                if (argument.kind === "enumeration") {
                  setShown((previous) => withProblem(previous, argument.name, null));
                }
              }}
              onLeave={() =>
                setShown((previous) =>
                  withProblem(
                    previous,
                    argument.name,
                    formProblems(command, values)[argument.name] ?? null,
                  ),
                )
              }
            />
          ))}
        </div>
      )}
      <div className="step-actions">
        <button
          type="button"
          className="button primary small"
          disabled={lost || sending || (sendBlocked !== null && unrecorded === null)}
          aria-describedby={sendBlocked ? `send-blocked-${index}` : undefined}
          onClick={submit}
        >
          {unrecorded === null ? `Send to ${addresses.spacecraft.name}` : "Record the sent Command"}
        </button>
        {sendBlocked && unrecorded === null && (
          <span id={`send-blocked-${index}`} className="muted">
            {sendBlocked}
          </span>
        )}
      </div>
      {problem && (
        <p className="step-problem" role="alert">
          {problem}
        </p>
      )}
      {confirming && (
        <ConfirmDialog
          to={addresses.spacecraft}
          title={confirming.title}
          confirm={confirming.confirm}
          onConfirm={() => void send()}
          onCancel={() => setConfirming(null)}
        >
          {confirming.body}
        </ConfirmDialog>
      )}
    </div>
  );
}

/** A sent Command's verification, as S5's history shows it: its stage and each step. */
export function CommandStepVerification({ row }: { row: HistoryRow | null }) {
  if (row === null) {
    return <p className="muted">Sent. Waiting for Yamcs's command history to list it.</p>;
  }
  return (
    <div className="command-step-verification" role="status">
      <StageChip row={row} />
      <span className="mono muted">{row.sentAt} UTC</span>
      {row.steps.map((each) => (
        <span key={each.name} className="verification-step">
          {each.name} <span className="mono">{each.status}</span>
        </span>
      ))}
      {row.message && <span className="muted">{row.message}</span>}
    </div>
  );
}
