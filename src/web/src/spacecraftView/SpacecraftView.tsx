import { knowledgeOf } from "./decidePicture";
import { DrawingLine, PictureAnnouncement, ProblemLine, StateLine } from "./PictureWords";
import { SceneCanvas } from "./SceneCanvas";
import { useDrawing } from "./useDrawing";
import { type SpacecraftPictureInputs, useSpacecraftPicture } from "./useSpacecraftPicture";
import "./SpacecraftView.css";

/** The words lie at the foot, so the spacecraft stands a little above the middle. */
const LIFT = 0.055;

type SpacecraftViewProps = SpacecraftPictureInputs & { onHide: () => void };

/**
 * The spacecraft in 3D over the Earth, measured or expected, and what the chosen Command would do.
 * Its words stand on their own when the browser can't draw.
 */
export function SpacecraftView({ onHide, ...inputs }: SpacecraftViewProps) {
  const view = useSpacecraftPicture(inputs);
  const { drawing, setDrawing, attempt, retry } = useDrawing();
  const { picture } = view;
  const knowledge = knowledgeOf(picture);
  return (
    <section className="spacecraft-view" aria-label="The spacecraft in 3D">
      <SceneCanvas
        key={attempt}
        view={view}
        drawing={drawing}
        onDrawing={setDrawing}
        camera="around"
        lift={LIFT}
        takesFocus={attempt > 0}
      />
      <StateLine view={view} />
      {picture && knowledge && (
        <ul className="spacecraft-legend" aria-label="What the lines mean" data-over-scene>
          {knowledge === "MEASURED" ? (
            <li className="measured">Measured</li>
          ) : (
            <li className="expected">Expected</li>
          )}
          {picture.dashed && (
            <li className="dashed">
              {picture.dashed.kind === "preview" ? "If you send this" : "Commanded"}
            </li>
          )}
        </ul>
      )}
      <div className="spacecraft-words">
        <div data-over-scene>
          {picture?.chosenNote && <p className="spacecraft-note">{picture.chosenNote}</p>}
          <p className="spacecraft-headline">{picture?.headline ?? "Waiting for the first data"}</p>
          <p className="spacecraft-detail">{picture?.detail}</p>
          <ProblemLine problem={view.problem} />
          <DrawingLine drawing={drawing} onRetry={retry} />
        </div>
        <button type="button" className="button small hide-view" onClick={onHide} data-over-scene>
          Hide the view
        </button>
      </div>
      <PictureAnnouncement view={view} />
    </section>
  );
}
