import { useId, useRef, useState } from "react";

import { ModalDialog } from "../controls/ModalDialog";
import { Select } from "../controls/Select";
import {
  type Spacecraft,
  SPACECRAFT_COLOURS,
  type SpacecraftColour,
  type SpacecraftModel,
} from "../mission/fleetApi";
import {
  addSpacecraft,
  type FoundOrbit,
  freeColours,
  lookUp,
  nameProblem,
  noradIdOf,
  simName,
} from "./fleetChanges";

/** Each model's mass, battery and imager, as its file in src/thrax/spacecraft_model/ gives them. */
const MODELS: readonly { value: SpacecraftModel; platform: string; gsd: string }[] = [
  { value: "3U", platform: "3.4 kg, 50 Wh", gsd: "16 m GSD" },
  { value: "6U", platform: "12 kg, 99 Wh", gsd: "4.7 m GSD" },
  { value: "8U", platform: "9.8 kg, 98 Wh", gsd: "4.7 m GSD" },
  { value: "16U", platform: "32 kg, 198 Wh", gsd: "1.5 m GSD" },
];

type AddSpacecraftDialogProps = {
  fleet: readonly Spacecraft[];
  onAdded: (noradId: number) => void;
  onClose: () => void;
};

function OrbitFound({ found }: { found: FoundOrbit }) {
  return (
    <dl className="found-orbit">
      <div>
        <dt>Satellite</dt>
        <dd>{found.objectName}</dd>
      </div>
      <div>
        <dt>Orbit</dt>
        <dd className="mono">
          {Math.round(found.meanAltitudeKm)} km · {found.inclinationDeg.toFixed(1)}°
        </dd>
      </div>
      <div>
        <dt>Element set</dt>
        <dd className="mono">{found.ageHours.toFixed(1)} h old</dd>
      </div>
    </dl>
  );
}

/** Add spacecraft: look the satellite up first, then name it and choose its colour and model. */
export function AddSpacecraftDialog({ fleet, onAdded, onClose }: AddSpacecraftDialogProps) {
  const id = useId();
  const number = useRef<HTMLInputElement>(null);
  const colours = freeColours(fleet);
  const [typed, setTyped] = useState("");
  const [found, setFound] = useState<FoundOrbit | null>(null);
  const [name, setName] = useState("");
  const [colour, setColour] = useState<SpacecraftColour>(colours[0] ?? "teal");
  const [model, setModel] = useState<SpacecraftModel>("6U");
  const [hasImager, setHasImager] = useState(true);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const wanted = noradIdOf(typed);
  const wrongName = found === null ? null : nameProblem(name, fleet);

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await action();
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const search = () =>
    run(async () => {
      if (wanted === null) return;
      const orbit = await lookUp(wanted);
      setFound(orbit);
      setName(simName(orbit.objectName));
    });
  const add = () =>
    run(async () => {
      if (found === null) return;
      await addSpacecraft({ noradId: found.noradId, name, colour, model, hasImager });
      onAdded(found.noradId);
    });

  return (
    <ModalDialog title="Add spacecraft" onClose={onClose} initialFocus={number}>
      <form
        className="add-spacecraft"
        onSubmit={(event) => {
          event.preventDefault();
          if (busy) return;
          if (found === null) void search();
          else if (found.problem === null && wrongName === null) void add();
        }}
      >
        <label className="field-label" htmlFor={`${id}-norad`}>
          NORAD number of the satellite it follows
        </label>
        <div className="norad-field">
          <input
            ref={number}
            id={`${id}-norad`}
            className="field-input mono"
            inputMode="numeric"
            autoComplete="off"
            placeholder="69903"
            value={typed}
            onChange={(event) => {
              setTyped(event.target.value);
              setFound(null);
              setProblem(null);
            }}
          />
          <button
            type="button"
            className={found ? "button" : "button primary"}
            disabled={wanted === null}
            aria-disabled={busy}
            onClick={() => {
              if (!busy) void search();
            }}
          >
            Look up
          </button>
        </div>
        <div role="status">{found && <OrbitFound found={found} />}</div>
        {found?.problem && (
          <p className="field-problem" role="alert">
            {found.problem}
          </p>
        )}
        {found && found.problem === null && (
          <>
            <label className="field-label" htmlFor={`${id}-name`}>
              Name
            </label>
            <input
              id={`${id}-name`}
              className={wrongName ? "field-input mono invalid" : "field-input mono"}
              value={name}
              aria-invalid={wrongName ? true : undefined}
              aria-describedby={wrongName ? `${id}-name-problem` : undefined}
              onChange={(event) => setName(event.target.value.toUpperCase())}
            />
            {wrongName && (
              <p id={`${id}-name-problem`} className="field-problem">
                {wrongName}
              </p>
            )}
            <fieldset className="colour-choices">
              <legend className="field-label">Colour</legend>
              {colours.map((each) => (
                <label key={each} className={each === colour ? "chosen" : undefined}>
                  <input
                    type="radio"
                    name={`${id}-colour`}
                    value={each}
                    checked={each === colour}
                    onChange={() => setColour(each)}
                  />
                  <span
                    className="colour-swatch"
                    style={{ background: SPACECRAFT_COLOURS[each] }}
                    aria-hidden="true"
                  />
                  {each}
                </label>
              ))}
            </fieldset>
            <Select
              label="Model"
              value={model}
              options={MODELS.map(({ value, platform, gsd }) => ({
                value,
                label: `${value} · ${platform}${hasImager ? `, ${gsd}` : ""}`,
              }))}
              onChange={setModel}
            />
            <label className="imager-choice">
              <input
                type="checkbox"
                checked={hasImager}
                onChange={(event) => setHasImager(event.target.checked)}
              />
              Carries an imager
            </label>
          </>
        )}
        {problem && (
          <p className="field-problem" role="alert">
            {problem}
          </p>
        )}
        <div className="confirm-actions">
          <button type="button" className="button" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            className="button primary"
            disabled={busy || found === null || found.problem !== null || wrongName !== null}
          >
            Add {found && found.problem === null && wrongName === null ? name : "spacecraft"}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
