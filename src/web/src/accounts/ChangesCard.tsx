import { useState } from "react";

import { formatUtcDayAndMinute } from "../passes/passTimes";
import { type AccountChange, CHANGES_AT_ONCE, readOlderChanges, UNREACHABLE } from "./accountsApi";
import { changeText } from "./changeText";
import { SkeletonRows } from "./SkeletonRows";

type ChangesCardProps = {
  /** The newest changes; null until the first answer. */
  newest: readonly AccountChange[] | null;
  lost: boolean;
};

/** Every change to an account, newest first: who, what, to whom and when. */
export function ChangesCard({ newest, lost }: ChangesCardProps) {
  // Everything read so far, by id: the newest page moves on while older ones are open.
  const [older, setOlder] = useState<readonly AccountChange[]>([]);
  const [reachedFirst, setReachedFirst] = useState(false);
  const [reading, setReading] = useState(false);
  const [failed, setFailed] = useState(false);
  const known = new Map([...older, ...(newest ?? [])].map((change) => [change.id, change]));
  const shown = [...known.values()].toSorted((one, other) => other.id - one.id);
  const last = shown.at(-1);
  const hasOlder = !reachedFirst && (newest?.length ?? 0) >= CHANGES_AT_ONCE;

  const readOlder = async () => {
    if (last === undefined) return;
    setReading(true);
    setFailed(false);
    try {
      const page = await readOlderChanges(last.id);
      // With the ones shown now, or those the newest page drops meanwhile would go missing.
      setOlder([...shown, ...page]);
      setReachedFirst(page.length < CHANGES_AT_ONCE);
    } catch {
      setFailed(true);
    } finally {
      setReading(false);
    }
  };

  return (
    <section className="surface card" aria-labelledby="account-changes-title">
      <div className="card-head">
        <h3 id="account-changes-title">Changes</h3>
      </div>
      {newest === null && <SkeletonRows />}
      <ol className={lost ? "account-changes greyed" : "account-changes"}>
        {shown.map((change) => (
          <li key={change.id}>
            <time dateTime={change.at}>{formatUtcDayAndMinute(change.at)} UTC</time>
            <span>{changeText(change)}</span>
          </li>
        ))}
      </ol>
      {hasOlder && (
        <button
          type="button"
          className="button small"
          disabled={reading || lost}
          onClick={() => void readOlder()}
        >
          Show older
        </button>
      )}
      {failed && (
        <p className="field-problem" role="alert">
          {UNREACHABLE}
        </p>
      )}
    </section>
  );
}
