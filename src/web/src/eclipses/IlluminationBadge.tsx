import type { IlluminationBadgeView } from "./illumination";
import { LightIcon } from "./LightIcon";
import "./IlluminationBadge.css";

/**
 * The illumination badge, in the readout bottom left: sunlit or eclipse now, how long it lasts, and
 * what comes next.
 * It isn't a live region, so a screen reader isn't read a countdown every second.
 */
export function IlluminationBadge({ view }: { view: IlluminationBadgeView }) {
  if (view.kind === "hidden") return null;
  if (view.kind === "predicting") {
    return (
      <section className="illumination-badge predicting" aria-label="Sunlight">
        <p className="illumination-lead">Predicting eclipses</p>
      </section>
    );
  }
  return (
    <section className={`illumination-badge${view.stale ? " stale" : ""}`} aria-label="Sunlight">
      <p className="illumination-lead">
        <LightIcon name={view.sunlit ? "sun" : "moon"} size={14} />
        {view.sunlit ? "Sunlit" : "Eclipse"}
        {view.left && <span className="illumination-left">{view.left}</span>}
      </p>
      <p className="illumination-detail">{view.detail}</p>
    </section>
  );
}
