import { useId, useState } from "react";

import { useMissionAddresses } from "../mission/useMissionAddresses";
import { type Alarm, acknowledgeAlarm } from "./alarmsApi";

type AcknowledgeFormProps = {
  alarm: Alarm;
  /** While Yamcs isn't answering, nothing can be acknowledged. */
  disabled: boolean;
  onAcknowledged: () => void;
  onCancel: () => void;
};

/** The comment field and Acknowledge, in the Alarm strip or under an S9 row; the comment is optional. */
export function AcknowledgeForm({
  alarm,
  disabled,
  onAcknowledged,
  onCancel,
}: AcknowledgeFormProps) {
  const addresses = useMissionAddresses();
  const commentId = useId();
  const [comment, setComment] = useState("");
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  return (
    <form
      className="acknowledge-form"
      onSubmit={(event) => {
        event.preventDefault();
        setSending(true);
        setProblem(null);
        acknowledgeAlarm(addresses, alarm, comment)
          .then(onAcknowledged)
          .catch((error: unknown) => setProblem((error as Error).message))
          .finally(() => setSending(false));
      }}
    >
      <label className="visually-hidden" htmlFor={commentId}>
        Comment, optional
      </label>
      <input
        id={commentId}
        className="field-input"
        placeholder="Comment (optional)"
        value={comment}
        maxLength={500}
        // oxlint-disable-next-line jsx-a11y/no-autofocus -- the form opens because Acknowledge was clicked
        autoFocus
        onChange={(event) => setComment(event.target.value)}
      />
      <button type="submit" className="button primary small" disabled={disabled || sending}>
        Acknowledge
      </button>
      <button type="button" className="button small" onClick={onCancel}>
        Cancel
      </button>
      {problem && (
        <p className="acknowledge-problem" role="alert">
          {problem}
        </p>
      )}
    </form>
  );
}
