import { useEffect, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Skeleton } from "../payload/Skeleton";
import { isLost, usePoll } from "../polling/usePoll";
import {
  deleteStretch,
  parseFetchProgress,
  parseReplayStatus,
  parseStretches,
  REPLAY_URL,
  startFetch,
  type Stretch,
} from "./replayApi";
import { fetchLine, stretchRow } from "./replayView";
import "./Replay.css";

const STRETCHES_POLL_MS = 10_000;
const FETCH_POLL_MS = 2_000;

/** Lucide `history`, as the design brief gives it for Replay. */
export function HistoryIcon() {
  return (
    <>
      <path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
      <path d="M3 3v5h5" />
      <path d="M12 7v5l4 2" />
    </>
  );
}

/** Wall-clock time, a second at a time: a fetch paces itself on real time, whatever the mission. */
function useWallClock(): number {
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);
  return nowMs;
}

/** S16, the Replay screen: real spacecraft's recorded telemetry, read-only. */
export function Replay() {
  return (
    <section className="screen replay" aria-labelledby="replay-title">
      <header className="screen-head">
        <div>
          <div className="replay-title-line">
            <h1 id="replay-title">Replay</h1>
            <span className="chip">READ-ONLY</span>
          </div>
          <p className="screen-line">Nothing open</p>
        </div>
        {/* The "?" comes with S16's first note, decoding a CatSat beacon by hand (Stage 29). */}
      </header>
      <div className="replay-layout">
        <SourcesCard />
      </div>
    </section>
  );
}

function SourcesCard() {
  const [deletions, setDeletions] = useState(0);
  const status = usePoll(`${REPLAY_URL}/status`, STRETCHES_POLL_MS, parseReplayStatus);
  const progress = usePoll(`${REPLAY_URL}/fetch`, FETCH_POLL_MS, parseFetchProgress);
  // A fetch that ends adds a stretch, and a deletion removes one: either reads the list again.
  const stretches = usePoll(`${REPLAY_URL}/stretches`, STRETCHES_POLL_MS, parseStretches, {
    refreshKey: `${progress.latest?.state}-${progress.latest?.stretch_id}-${deletions}`,
  });
  const nowMs = useWallClock();
  const [problem, setProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Stretch | null>(null);
  const fetching = progress.latest?.state === "fetching";

  const fetchNow = async () => {
    setProblem(null);
    try {
      await startFetch();
    } catch (error) {
      setProblem((error as Error).message);
    }
  };

  const lost = isLost(stretches) || isLost(status);
  const line = progress.latest === null ? null : fetchLine(progress.latest, nowMs);
  const noToken = status.latest?.token_set === false;

  return (
    <section
      className={`glass card replay-sources${lost ? " greyed" : ""}`}
      aria-labelledby="replay-sources-title"
    >
      <div className="card-head">
        <h3 id="replay-sources-title">Sources</h3>
      </div>
      <h4 className="replay-source-name">CatSat · SatNOGS</h4>
      {stretches.latest === null ? (
        lost ? (
          <p className="muted" role="status">
            The replay service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={2} />
        )
      ) : stretches.latest.length === 0 ? (
        <p className="muted">No CatSat stretches yet. Fetch the last 2 weeks.</p>
      ) : (
        <ul className="replay-stretches">
          {stretches.latest.map((stretch) => {
            const row = stretchRow(stretch);
            return (
              <li key={row.id}>
                <div>
                  <span className="replay-stretch-span">{row.span}</span>
                  <span className="muted">
                    {row.frames} · {row.orbit}
                  </span>
                  {row.partial !== null && <span className="replay-partial">{row.partial}</span>}
                </div>
                <button type="button" className="button small" onClick={() => setDeleting(stretch)}>
                  Delete
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <div className="replay-fetch">
        <button
          type="button"
          className="button primary"
          disabled={noToken || fetching || status.latest === null}
          onClick={() => void fetchNow()}
        >
          Fetch the last 2 weeks of CatSat
        </button>
        {noToken && (
          <p className="replay-reason">
            Add your SatNOGS DB token to .env as THRAX_SATNOGS_TOKEN, then restart replay.
          </p>
        )}
        {problem !== null && <p className="replay-reason">{problem}</p>}
        {line !== null && (
          <p className="replay-progress mono" role="status">
            {line}
          </p>
        )}
      </div>
      <p className="replay-credit muted">
        Frames from SatNOGS, CC BY-SA 4.0. Decoded by Thrax&apos;s CatSat spacecraft database.
      </p>
      {deleting !== null && (
        <ConfirmDialog
          title={`Delete the stretch ${stretchRow(deleting).span}?`}
          confirm="Delete stretch"
          onCancel={() => setDeleting(null)}
          onConfirm={async () => {
            const stretch = deleting;
            setDeleting(null);
            try {
              await deleteStretch(stretch.id);
              setDeletions((each) => each + 1);
            } catch (error) {
              setProblem((error as Error).message);
            }
          }}
        >
          Its {stretchRow(deleting).frames} are deleted. SatNOGS keeps only recent weeks, so it may
          not be fetched again.
        </ConfirmDialog>
      )}
    </section>
  );
}
