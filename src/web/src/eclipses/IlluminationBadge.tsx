import type { IlluminationBadgeView } from "./illumination";
import { LightIcon } from "./LightIcon";
import "./IlluminationBadge.css";

/**
 * The illumination badge, bottom left: sunlit or eclipse now, and the countdown to the change.
 * It isn't a live region, so a screen reader isn't read a countdown every second.
 */
export function IlluminationBadge({ view }: { view: IlluminationBadgeView }) {
  if (view.kind === "hidden") return null;
  if (view.kind === "predicting") {
    return (
      <section className="glass illumination-badge predicting" aria-label="Sunlight">
        <p className="illumination-lead">Predicting eclipses</p>
      </section>
    );
  }
  return (
    <section
      className={`glass illumination-badge${view.stale ? " stale" : ""}`}
      aria-label="Sunlight"
    >
      <LightIcon name={view.sunlit ? "sun" : "moon"} size={18} />
      <div>
        <p className="illumination-lead">{view.lead}</p>
        {view.detail && <p className="illumination-detail mono">{view.detail}</p>}
      </div>
    </section>
  );
}
