import { useId } from "react";

import { Select } from "../controls/Select";
import { argumentHelp, argumentLabel } from "./commandForm";
import type { CommandArgument } from "./commandingApi";

type ArgumentFieldProps = {
  argument: CommandArgument;
  value: string;
  problem: string | null;
  onChange: (value: string) => void;
  onLeave: () => void;
};

/** One argument's field, with its unit and range as helper text and its problem under it. */
export function ArgumentField({ argument, value, problem, onChange, onLeave }: ArgumentFieldProps) {
  const id = useId();
  const label = argumentLabel(argument);
  const help = argumentHelp(argument);
  const problemId = `${id}-problem`;
  return (
    <div className="argument-field" data-argument={argument.name}>
      {argument.kind === "enumeration" ? (
        <Select
          label={label}
          value={value}
          options={[
            { value: "", label: `Choose a ${label}` },
            ...argument.choices.map((choice) => ({ value: choice, label: choice })),
          ]}
          onChange={onChange}
        />
      ) : (
        <>
          <label htmlFor={id} className="field-label">
            {label}
          </label>
          {help && (
            <p id={`${id}-help`} className="field-help">
              {help}
            </p>
          )}
          <input
            id={id}
            className={problem ? "field-input mono invalid" : "field-input mono"}
            inputMode={
              argument.kind === "integer"
                ? "numeric"
                : argument.kind === "decimal"
                  ? "decimal"
                  : undefined
            }
            value={value}
            aria-invalid={problem !== null}
            aria-describedby={[help ? `${id}-help` : "", problem ? problemId : ""].join(" ").trim()}
            onChange={(event) => onChange(event.target.value)}
            onBlur={onLeave}
          />
        </>
      )}
      {problem && (
        <p id={problemId} className="field-problem">
          {problem}
        </p>
      )}
    </div>
  );
}
