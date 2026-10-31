import { useMissionAddresses } from "../mission/useMissionAddresses";
import { isLost, usePoll } from "../polling/usePoll";
import { parsePassLog, passLogUrl } from "../stations/passLogApi";
import { lastPassRows, type NextPassView, noPassesLoggedText } from "./overviewView";

// A Pass is logged only at its LOS, so a slow poll is enough.
const PASS_LOG_POLL_MS = 15_000;
const LAST_PASSES = 10;

const MARGIN_TONES = { ok: "nominal", warn: "warning", alarm: "alarm" } as const;

type LastPassesCardProps = {
  nextPass: NextPassView;
  nowMs: number;
  /** Open Ground Stations on this station's card. */
  onOpenStation: (stationId: string) => void;
};

/** The last 10 passes from the Ground Station Emulator's pass log, newest first. */
export function LastPassesCard({ nextPass, nowMs, onOpenStation }: LastPassesCardProps) {
  const passLog = usePoll(
    `${passLogUrl(useMissionAddresses())}?limit=${LAST_PASSES}`,
    PASS_LOG_POLL_MS,
    parsePassLog,
  );
  const stale = isLost(passLog);
  const rows = lastPassRows(passLog.latest ?? [], nowMs);

  return (
    <section
      className={`glass card overview-passes span2${stale ? " greyed" : ""}`}
      aria-labelledby="overview-passes-title"
    >
      <div className="card-head">
        <h3 id="overview-passes-title">Last passes</h3>
      </div>
      {passLog.latest === null && !stale && (
        <div className="skeleton-card" aria-hidden="true">
          {[0, 1, 2].map((row) => (
            <span key={row} className="skeleton line" />
          ))}
        </div>
      )}
      {passLog.latest !== null && rows.length === 0 && (
        <p className="muted">{noPassesLoggedText(nextPass)}</p>
      )}
      {rows.length > 0 && (
        <table className="passes-table">
          <thead>
            <tr>
              <th scope="col">Station</th>
              <th scope="col">AOS</th>
              <th scope="col">Duration</th>
              <th scope="col">Frames</th>
              <th scope="col">Best Link margin</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} onClick={() => onOpenStation(row.stationId)}>
                <th scope="row">
                  <button
                    type="button"
                    className="text-link"
                    onClick={(event) => {
                      // The row's own click opens it too; once is enough.
                      event.stopPropagation();
                      onOpenStation(row.stationId);
                    }}
                  >
                    {row.station}
                    <span className="visually-hidden">: open in Ground Stations</span>
                  </button>
                  {row.cut && (
                    <span className="chip cut" title="The emulator stopped during this Pass">
                      CUT
                    </span>
                  )}
                </th>
                <td className="mono">{row.aos}</td>
                <td className="mono">{row.duration}</td>
                <td className="mono">{row.frames}</td>
                <td>
                  <span className="margin-cell">
                    <span
                      className={`margin-bar ${MARGIN_TONES[row.marginState]}`}
                      aria-hidden="true"
                    >
                      <i style={{ width: `${row.marginFill * 100}%` }} />
                    </span>
                    <span className="mono">{row.margin}</span>
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {stale && (
        <p className="overview-retrying">
          The Ground Station Emulator isn&apos;t responding. Retrying.
        </p>
      )}
    </section>
  );
}
