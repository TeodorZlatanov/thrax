import { useId } from "react";

import { ACCESS_NAMES, type Access } from "../session/access";

const WHAT_IT_DOES: Record<keyof Access, string> = {
  isOperator: "Flies the spacecraft and keeps the records.",
  isInstructor: "Runs Scenarios, and sees their faults.",
  managesAccounts: "Invites people and changes their roles.",
};

type AccessChoicesProps = {
  access: Access;
  onChange: (access: Access) => void;
  disabled?: boolean;
};

/** What someone may do beside looking, each part a checkbox. With none they are a Viewer. */
export function AccessChoices({ access, onChange, disabled = false }: AccessChoicesProps) {
  const id = useId();
  return (
    <fieldset className="access-choices" disabled={disabled}>
      <legend className="field-label">Roles</legend>
      {ACCESS_NAMES.map(({ part, name }) => (
        <div key={part}>
          <input
            id={`${id}-${part}`}
            type="checkbox"
            checked={access[part]}
            aria-describedby={`${id}-${part}-does`}
            onChange={(event) => onChange({ ...access, [part]: event.target.checked })}
          />
          <label htmlFor={`${id}-${part}`}>{name}</label>
          <small id={`${id}-${part}-does`} className="muted">
            {WHAT_IT_DOES[part]}
          </small>
        </div>
      ))}
      <p className="field-help">Everyone can look at every screen but the Instructor&apos;s.</p>
    </fieldset>
  );
}
