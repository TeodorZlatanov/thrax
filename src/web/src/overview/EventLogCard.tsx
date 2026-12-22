import { isLost, usePoll } from "../polling/usePoll";
import { KindIcon } from "../logbook/Logbook";
import { logbookUrl, parseLogbook } from "../logbook/logbookApi";
import { entryRows } from "../logbook/logbookView";
import { shiftRecords } from "../mission/missionAddresses";
import { SpacecraftName } from "../mission/SpacecraftName";
import { spacecraftOf, useFleet } from "../mission/useFleet";
import { useMissionAddresses } from "../mission/useMissionAddresses";

const NEWEST = 8;
// The Logbook gains entries within seconds of what they record; the card needn't be faster.
const EVENT_LOG_POLL_MS = 10_000;

type EventLogCardProps = {
  /** Open the Logbook on a UTC day, `YYYY-MM-DD`, or on today when null. */
  onOpenLogbook: (day: string | null) => void;
};

/** The mock's event log: the newest Logbook entries, each opening the Logbook on its day. */
export function EventLogCard({ onOpenLogbook }: EventLogCardProps) {
  const addresses = useMissionAddresses();
  const fleet = useFleet();
  const poll = usePoll(
    logbookUrl(shiftRecords(addresses), { limit: String(NEWEST) }),
    EVENT_LOG_POLL_MS,
    parseLogbook,
  );
  const stale = isLost(poll);
  const rows = entryRows(poll.latest ?? []);

  return (
    <section
      className={`surface card overview-events${stale ? " greyed" : ""}`}
      aria-labelledby="overview-events-title"
    >
      <div className="card-head">
        <h3 id="overview-events-title">Event log</h3>
        <button type="button" className="button small" onClick={() => onOpenLogbook(null)}>
          Open Logbook
        </button>
      </div>
      {poll.latest === null && !stale && (
        <div className="skeleton-card" aria-hidden="true">
          {[0, 1, 2, 3].map((row) => (
            <span key={row} className="skeleton line" />
          ))}
        </div>
      )}
      {poll.latest !== null && rows.length === 0 && <p className="muted">Nothing logged yet.</p>}
      {rows.length > 0 && (
        <ol className="event-log">
          {rows.map((row) => {
            const spacecraft =
              fleet.spacecraft.length > 1 ? spacecraftOf(fleet, row.mission) : null;
            return (
              <li key={row.id}>
                <button
                  type="button"
                  className="event-log-entry"
                  onClick={() => onOpenLogbook(row.day)}
                >
                  <KindIcon kind={row.kind} tone={row.tone} />
                  <span className="event-log-text">
                    {spacecraft && <SpacecraftName spacecraft={spacecraft} />} {row.text}
                  </span>
                  <time className="mono muted">{row.time}</time>
                </button>
              </li>
            );
          })}
        </ol>
      )}
      {stale && (
        <p className="overview-retrying">The ops service isn&apos;t responding. Retrying.</p>
      )}
    </section>
  );
}
