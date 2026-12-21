import { knowledgeOf } from "./decidePicture";
import type { Drawing } from "./useDrawing";
import type { SpacecraftPictureView } from "./useSpacecraftPicture";
import "./PictureWords.css";

/** MEASURED or EXPECTED, where the Telemetry comes from, and the country below. */
export function StateLine({ view: { picture, over } }: { view: SpacecraftPictureView }) {
  const knowledge = knowledgeOf(picture);
  return (
    <div className="spacecraft-state">
      {knowledge && (
        <span className={knowledge === "MEASURED" ? "chip nominal" : "chip"} data-over-scene>
          {knowledge}
        </span>
      )}
      {picture?.source && <span data-over-scene>{picture.source}</span>}
      {over && (
        <span className={over.stale ? "spacecraft-over stale" : "spacecraft-over"} data-over-scene>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0" />
            <circle cx="12" cy="10" r="3" />
          </svg>
          {over.text}
        </span>
      )}
    </div>
  );
}

/** Tells a screen reader when the mode changes, or measured becomes expected; never the numbers. */
export function PictureAnnouncement({ view: { picture } }: { view: SpacecraftPictureView }) {
  const knowledge = knowledgeOf(picture);
  return (
    <p className="visually-hidden" role="status">
      {knowledge && `${knowledge}, ${picture?.mode}`}
    </p>
  );
}

/** What is missing, in amber; nothing while everything answers. */
export function ProblemLine({ problem }: { problem: string | null }) {
  if (!problem) return null;
  return (
    <p className="spacecraft-problem" role="status">
      {problem}
    </p>
  );
}

/** How the drawing itself stands, told as it changes; nothing once it is drawn. */
export function DrawingLine({ drawing, onRetry }: { drawing: Drawing; onRetry: () => void }) {
  return (
    <div role="status">
      {drawing === "loading" && <p className="spacecraft-detail">Loading the view</p>}
      {drawing === "unsupported" && (
        <p className="spacecraft-problem">
          This browser can&apos;t draw the 3D view. Turn on hardware acceleration in its settings,
          then reload.
        </p>
      )}
      {drawing === "stopped" && (
        <p className="spacecraft-problem">
          The 3D view stopped.{" "}
          <button type="button" className="button small" onClick={onRetry}>
            Retry
          </button>
        </p>
      )}
    </div>
  );
}
