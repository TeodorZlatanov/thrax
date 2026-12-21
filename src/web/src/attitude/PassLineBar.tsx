import type { CSSProperties } from "react";

import { useWidth } from "../telemetry/useWidth";
import { commandDots, type LineMark, labelLeft, type PassLine, shownLabels } from "./passLine";

type PassLineBarProps = {
  line: PassLine | null;
  /** Why there is no line, as the pill in the top bar says it. */
  missing: string;
  /** The predictions are paused, so the line is as it was. */
  greyed: boolean;
  onOpenCommand: (id: string) => void;
};

const percent = (share: number) => `${(share * 100).toFixed(2)}%`;

/** The Pass along the foot: where it is now, the eclipse, and each Command sent in it. */
export function PassLineBar({ line, missing, greyed, onOpenCommand }: PassLineBarProps) {
  const [ref, width] = useWidth<HTMLElement>();
  const dots = line ? commandDots(line, width) : [];
  const shown = line && shownLabels(line, dots, width);
  const words = (mark: LineMark, alignment: string, how: CSSProperties = {}) => (
    <span className={`pass-line-words ${alignment}`} style={how}>
      {mark.name}
      <small className="mono">{mark.time}</small>
    </span>
  );
  const dot = (mark: LineMark) => (
    <i className="pass-line-dot" style={{ left: percent(mark.share) }} aria-hidden="true" />
  );
  return (
    <section
      ref={ref}
      className={greyed ? "pass-line greyed" : "pass-line"}
      aria-label="The Pass"
      data-over-scene
    >
      {!line && <p>{missing}.</p>}
      {line && shown && (
        <>
          <div className="pass-line-track" aria-hidden="true">
            <div className="pass-line-fill" style={{ width: percent(line.now) }} />
            {line.eclipses.map(({ from, to }) => (
              <div
                key={from}
                className="pass-line-eclipse"
                style={{ left: percent(from), width: percent(to - from) }}
              />
            ))}
          </div>
          {dot(line.start)}
          {words(line.start, "from-left", { left: 0 })}
          {line.changes.map((change) => (
            <div key={change.time}>
              {dot(change)}
              {shown.changes.has(change)
                ? words(change, "from-left", { left: labelLeft(change, width) })
                : words(change, "visually-hidden")}
            </div>
          ))}
          {dot(line.end)}
          {words(line.end, "from-right", { right: 0 })}
          {dots.map((dot) => (
            <button
              key={dot.id}
              type="button"
              className="pass-line-command"
              style={{ left: dot.xPx }}
              aria-label={`${dot.name}, sent ${dot.time}, ${dot.stage}: open in Commanding`}
              title={`${dot.name} · ${dot.time} · ${dot.stage}`}
              onClick={() => onOpenCommand(dot.id)}
            />
          ))}
          {dots
            .filter((dot) => shown.dots.has(dot))
            .map((dot) => (
              <span
                key={dot.id}
                className="pass-line-name"
                style={{ left: labelLeft(dot, width) }}
                aria-hidden="true"
              >
                <small className="mono">{dot.stage.toLowerCase()}</small>
                {dot.name}
              </span>
            ))}
          <i className="pass-line-now" style={{ left: percent(line.now) }} aria-hidden="true" />
        </>
      )}
    </section>
  );
}
