import { SPACECRAFT_COLOURS, type SpacecraftIdentity } from "../mission/fleetApi";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassPlan } from "./passPlanApi";
import { clockText, hourMarks, type TimelineBar, timelineRows } from "./passPlanView";

type Named = Pick<SpacecraftIdentity, "name" | "colour">;

const LANE_PX = 13;
const ROW_PADDING_PX = 8;

function Bar({
  bar,
  spacecraft,
  onOpen,
}: {
  bar: TimelineBar;
  spacecraft: Named;
  onOpen: (conflictId: string) => void;
}) {
  const colour = SPACECRAFT_COLOURS[spacecraft.colour];
  const label = `${spacecraft.name}, ${clockText(bar.pass.aosMs)} to ${clockText(bar.pass.losMs)} UTC`;
  const style = {
    left: `${bar.whole.left}%`,
    width: `${bar.whole.width}%`,
    top: bar.lane * LANE_PX + ROW_PADDING_PX / 2,
    borderColor: colour,
  };
  const parts = bar.served.map((part) => (
    <span
      key={part.left}
      className="plan-bar-served"
      style={{
        left: `${((part.left - bar.whole.left) / bar.whole.width) * 100}%`,
        width: `${(part.width / bar.whole.width) * 100}%`,
        background: colour,
      }}
    />
  ));
  const { conflictId } = bar;
  if (conflictId === null) {
    return (
      <span className="plan-bar" style={style} title={label} role="img" aria-label={label}>
        {parts}
      </span>
    );
  }
  return (
    <button
      type="button"
      className="plan-bar"
      style={style}
      title={`${label} · Station conflict`}
      aria-label={`${label}. Open its Station conflict`}
      onClick={() => onOpen(conflictId)}
    >
      {parts}
    </button>
  );
}

/** The plan's 24 hours, a row for each station: a filled bar is served, an outline is not. */
export function PlanTimeline({
  plan,
  stations,
  spacecraftOf,
  onOpenConflict,
}: {
  plan: PassPlan;
  stations: readonly GroundStation[];
  spacecraftOf: (noradId: number) => Named;
  onOpenConflict: (conflictId: string) => void;
}) {
  const rows = timelineRows(
    plan,
    stations.map((station) => station.id),
  );
  const marks = hourMarks(plan);
  return (
    <section className="surface card" aria-labelledby="plan-timeline-title">
      <div className="card-head">
        <h3 id="plan-timeline-title">Next 24 hours</h3>
        <span className="muted">Filled: has the station · Outline: another spacecraft has it</span>
      </div>
      <div className="plan-timeline">
        <div className="plan-stations" aria-hidden="true">
          {rows.map((row, index) => (
            <span key={row.stationId} style={{ height: row.lanes * LANE_PX + ROW_PADDING_PX }}>
              {stations[index].name}
            </span>
          ))}
        </div>
        {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- scrolls with the arrow keys */}
        <div className="plan-scroll" role="group" aria-label="Passes by station" tabIndex={0}>
          <div className="plan-day">
            {marks.map((mark) => (
              <span key={mark.left} className="plan-mark" style={{ left: `${mark.left}%` }} />
            ))}
            {rows.map((row, index) => (
              <div
                key={row.stationId}
                className="plan-row"
                role="group"
                aria-label={stations[index].name}
                style={{ height: row.lanes * LANE_PX + ROW_PADDING_PX }}
              >
                {row.bars.map((bar) => (
                  <Bar
                    key={`${bar.pass.spacecraft} ${bar.pass.passId}`}
                    bar={bar}
                    spacecraft={spacecraftOf(bar.pass.spacecraft)}
                    onOpen={onOpenConflict}
                  />
                ))}
              </div>
            ))}
            <div className="plan-axis" aria-hidden="true">
              {marks.map((mark) => (
                <span key={mark.left} className="mono" style={{ left: `${mark.left}%` }}>
                  {mark.text}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
