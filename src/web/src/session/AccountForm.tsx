import { type FormEvent, type RefObject, useLayoutEffect, useRef, useState } from "react";

import { AccountField } from "./AccountField";
import type { Field } from "./accountFields";
import type { Outcome, SignedInAccount } from "./sessionApi";
import { useTimeLeft } from "./useTimeLeft";

type Values = Record<"name" | "username" | "password", string>;

type AccountFormProps = {
  fields: readonly (Field & { name: keyof Values })[];
  action: string;
  submit: (values: Values) => Promise<Outcome>;
  onSignedIn: (account: SignedInAccount) => void;
  /** What only some forms can hear: the first account exists, or the link has ended. */
  onEnded?: (outcome: Outcome["kind"]) => void;
  /** The accounts service isn't answering, so nothing can be sent. */
  unreachable: boolean;
  /** The username to start with, of whoever was signed in. */
  username?: string;
  /** Given the first field still to fill, for a dialog to open on. */
  opensOn?: RefObject<HTMLInputElement | null>;
  /** Said under the button when nothing is wrong. */
  hint?: string;
};

/**
 * A form of the sign-in page. It keeps what was typed through every refusal but a wrong password,
 * and moves the focus to the first field with a problem.
 */
export function AccountForm({
  fields,
  action,
  submit,
  onSignedIn,
  onEnded,
  unreachable,
  username = "",
  opensOn,
  hint,
}: AccountFormProps) {
  const form = useRef<HTMLFormElement>(null);
  const [values, setValues] = useState<Values>({ name: "", username, password: "" });
  const [problem, setProblem] = useState<{ field: string; text: string } | null>(null);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);
  const [waiting, waitUntil] = useTimeLeft();

  const focus = (field: string) => {
    form.current?.querySelector<HTMLInputElement>(`[name="${field}"]`)?.focus();
  };

  const refuse = (field: string, text: string) => {
    setProblem({ field, text });
    focus(field);
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (sending || unreachable || waiting !== null) return;
    const empty = fields.find((field) => values[field.name].trim() === "");
    if (empty) {
      refuse(empty.name, empty.missing);
      return;
    }
    setProblem(null);
    setFailed(false);
    setSending(true);
    const outcome = await submit(values);
    setSending(false);
    switch (outcome.kind) {
      case "signed-in":
        onSignedIn(outcome.account);
        break;
      case "wrong":
        setValues((typed) => ({ ...typed, password: "" }));
        refuse("password", "Wrong username or password.");
        break;
      case "field":
        refuse(outcome.field, outcome.problem);
        break;
      case "wait":
        waitUntil(outcome.untilMs);
        break;
      case "unreachable":
        setFailed(true);
        break;
      default:
        onEnded?.(outcome.kind);
    }
  };

  let reason: React.ReactNode = hint;
  if (unreachable) reason = "Thrax can't check accounts right now. Retrying.";
  else if (failed) reason = "Thrax couldn't check that. Try again.";
  else if (waiting !== null) {
    reason = (
      <>
        Too many tries. Try again in <span className="mono">{waiting}</span>.
      </>
    );
  }

  // As the form opens, on the first field still to fill.
  const [first] = useState(() => fields.find((field) => values[field.name] === "")?.name);
  const ownFirstField = useRef<HTMLInputElement>(null);
  const firstField = opensOn ?? ownFirstField;
  // Before the form is drawn, so whoever types at once types into it.
  useLayoutEffect(() => firstField.current?.focus(), [firstField]);

  return (
    <form ref={form} className="account-form" noValidate onSubmit={(event) => void send(event)}>
      {fields.map((field) => (
        <AccountField
          key={field.name}
          field={field}
          value={values[field.name]}
          onChange={(value) => {
            setValues((typed) => ({ ...typed, [field.name]: value }));
            if (problem?.field === field.name) setProblem(null);
          }}
          problem={problem?.field === field.name ? problem.text : null}
          input={field.name === first ? firstField : undefined}
        />
      ))}
      <button
        type="submit"
        className="button primary"
        aria-busy={sending}
        disabled={sending || unreachable || waiting !== null}
      >
        {sending && <span className="spinner" aria-hidden="true" />}
        {action}
      </button>
      {/* It counts down each second, which a screen reader shouldn't read out each time. */}
      <p className="action-reason" role={waiting === null ? "status" : undefined}>
        {reason}
      </p>
    </form>
  );
}
