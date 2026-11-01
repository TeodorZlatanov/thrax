import { useEffect, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Skeleton } from "../payload/Skeleton";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { FIRST_PLOTS } from "./catsatParameters";
import {
  deleteStretch,
  type OpenProgress,
  openStretch,
  parseFetchProgress,
  parseOpenProgress,
  parseReplayStatus,
  parseStretches,
  parseTimeline,
  REPLAY_URL,
  startFetch,
  type FetchProgress,
  type Stretch,
} from "./replayApi";
import { ReplayPlot } from "./ReplayPlot";
import { fetchLine, openLine, stretchRow, timelineView } from "./replayView";
import "./Replay.css";

const STRETCHES_POLL_MS = 10_000;
const FETCH_POLL_MS = 2_000;
const OPEN_POLL_MS = 1_000;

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
  const [deletions, setDeletions] = useState(0);
  const progress = usePoll(`${REPLAY_URL}/fetch`, FETCH_POLL_MS, parseFetchProgress);
  // A fetch that ends adds a stretch, and a deletion removes one: either reads the list again.
  const stretches = usePoll(`${REPLAY_URL}/stretches`, STRETCHES_POLL_MS, parseStretches, {
    refreshKey: `${progress.latest?.state}-${progress.latest?.stretch_id}-${deletions}`,
  });
  const open = usePoll(`${REPLAY_URL}/open`, OPEN_POLL_MS, parseOpenProgress);
  const openStretchRecord =
    open.latest?.state === "open"
      ? (stretches.latest?.find((each) => each.id === open.latest?.stretch_id) ?? null)
      : null;

  return (
    <section className="screen replay" aria-labelledby="replay-title">
      <header className="screen-head">
        <div>
          <div className="replay-title-line">
            <h1 id="replay-title">Replay</h1>
            <span className="chip">READ-ONLY</span>
          </div>
          <p className="screen-line">{openLine(open.latest, stretches.latest ?? [])}</p>
        </div>
        {/* The "?" comes with S16's first note, decoding a CatSat beacon by hand (Stage 29). */}
      </header>
      <div className="replay-layout">
        <SourcesCard
          stretches={stretches}
          progress={progress}
          open={open.latest}
          onDeleted={() => setDeletions((each) => each + 1)}
        />
        <div className="replay-column">
          {openStretchRecord !== null && open.latest !== null && (
            <>
              <TimelineCard stretch={openStretchRecord} />
              <PlotsCard stretch={openStretchRecord} openKey={`${open.latest.stretch_id}`} />
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function TimelineCard({ stretch }: { stretch: Stretch }) {
  const timeline = usePoll(
    `${REPLAY_URL}/stretches/${encodeURIComponent(stretch.id)}/timeline`,
    STRETCHES_POLL_MS,
    parseTimeline,
  );
  const view =
    timeline.latest === null ? null : timelineView(timeline.latest, stretch.start, stretch.end);
  return (
    <section
      className={`glass card replay-timeline${isLost(timeline) ? " greyed" : ""}`}
      aria-labelledby="replay-timeline-title"
    >
      <div className="card-head">
        <h3 id="replay-timeline-title">Timeline</h3>
        <span className="muted">{stretchRow(stretch).span}</span>
      </div>
      {view === null ? (
        isLost(timeline) ? (
          <p className="muted" role="status">
            The replay service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={1} />
        )
      ) : (
        <>
          <div className="replay-timeline-strip" role="list" aria-label="When anyone heard CatSat">
            {view.bars.map((bar) => (
              <span
                key={bar.key}
                role="listitem"
                className="replay-timeline-bar"
                style={{ left: `${bar.left * 100}%`, width: `${bar.width * 100}%` }}
                title={bar.label}
                aria-label={bar.label}
              />
            ))}
          </div>
          <p className="muted replay-timeline-note">
            {view.bars.length} {view.bars.length === 1 ? "observation" : "observations"}
            {view.note !== null && ` · ${view.note}`}
          </p>
        </>
      )}
    </section>
  );
}

function PlotsCard({ stretch, openKey }: { stretch: Stretch; openKey: string }) {
  const [parameters, setParameters] = useState<string[]>([...FIRST_PLOTS]);
  const startMs = Date.parse(stretch.start);
  const endMs = Date.parse(stretch.end);
  return (
    <section className="glass card replay-plots" aria-labelledby="replay-plots-title">
      <div className="card-head">
        <h3 id="replay-plots-title">Plots</h3>
        <span className="muted">The whole stretch, at CatSat&apos;s onboard time</span>
      </div>
      {parameters.map((parameter, index) => (
        <ReplayPlot
          key={index}
          parameter={parameter}
          onParameterChange={(name) =>
            setParameters((current) => current.map((each, at) => (at === index ? name : each)))
          }
          startMs={startMs}
          endMs={endMs}
          readKey={openKey}
        />
      ))}
    </section>
  );
}

type SourcesCardProps = {
  stretches: Poll<Stretch[]>;
  progress: Poll<FetchProgress>;
  open: OpenProgress | null;
  onDeleted: () => void;
};

function SourcesCard({ stretches, progress, open, onDeleted }: SourcesCardProps) {
  const status = usePoll(`${REPLAY_URL}/status`, STRETCHES_POLL_MS, parseReplayStatus);
  const nowMs = useWallClock();
  const [problem, setProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Stretch | null>(null);
  const fetching = progress.latest?.state === "fetching";
  const opening = open?.state === "opening";

  const openNow = async (stretch: Stretch) => {
    setProblem(null);
    try {
      await openStretch(stretch.id);
    } catch (error) {
      setProblem((error as Error).message);
    }
  };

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
                <span className="replay-stretch-actions">
                  <button
                    type="button"
                    className="button small"
                    disabled={opening}
                    aria-pressed={open?.stretch_id === stretch.id && open.state === "open"}
                    onClick={() => void openNow(stretch)}
                  >
                    {open?.stretch_id === stretch.id && open.state === "open"
                      ? "Open again"
                      : "Open"}
                  </button>
                  <button
                    type="button"
                    className="button small"
                    disabled={opening && open?.stretch_id === stretch.id}
                    onClick={() => setDeleting(stretch)}
                  >
                    Delete
                  </button>
                </span>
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
              onDeleted();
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
