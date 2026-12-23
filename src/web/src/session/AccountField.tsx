import { type RefObject, useId, useState } from "react";

import type { Field } from "./accountFields";

function ProblemIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="10" />
      <path d="M12 8v4M12 16h.01" />
    </svg>
  );
}

type AccountFieldProps = {
  field: Field;
  value: string;
  onChange: (value: string) => void;
  /** What is wrong with it, said under it; null when nothing is. */
  problem: string | null;
  input?: RefObject<HTMLInputElement | null>;
};

/** One field about an account, with its problem tied to it. A password has a Show button. */
export function AccountField({ field, value, onChange, problem, input }: AccountFieldProps) {
  const id = useId();
  const [showing, setShowing] = useState(false);
  const isPassword = field.autoComplete.endsWith("password");
  const described = [field.help && `${id}-help`, problem && `${id}-problem`].filter(Boolean);
  return (
    <div className="account-field">
      <label className="field-label" htmlFor={id}>
        {field.label}
      </label>
      {field.help && (
        <span id={`${id}-help`} className="field-help">
          {field.help}
        </span>
      )}
      <div className="account-input">
        <input
          ref={input}
          id={id}
          name={field.name}
          className={`field-input${problem ? " invalid" : ""}`}
          type={isPassword && !showing ? "password" : "text"}
          autoComplete={field.autoComplete}
          autoCapitalize={field.name === "name" ? "words" : "none"}
          spellCheck={false}
          aria-invalid={problem !== null}
          aria-describedby={described.join(" ") || undefined}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
        {isPassword && (
          <button
            type="button"
            className="show-password"
            aria-label={`${showing ? "Hide" : "Show"} ${field.label.toLowerCase()}`}
            onClick={() => setShowing((was) => !was)}
          >
            {showing ? "Hide" : "Show"}
          </button>
        )}
      </div>
      {problem && (
        <span id={`${id}-problem`} className="field-problem account-problem" role="alert">
          <ProblemIcon />
          {problem}
        </span>
      )}
    </div>
  );
}
