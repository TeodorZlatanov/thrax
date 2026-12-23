import { type KeyboardEvent, type PointerEvent, useEffect, useId, useRef, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { Select } from "../controls/Select";
import { NotesButton } from "../notes/NotesButton";
import { Skeleton } from "../payload/Skeleton";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { parseArchivePage } from "../telemetry/archivedSeries";
import { FIRST_PLOTS_OF, parameterInfo } from "./replayParameters";
import {
  changePlayhead,
  deleteStretch,
  frameAtUrl,
  type OpenProgress,
  addMark,
  editMark,
  type Mark,
  type MarkDraft,
  openStretch,
  openWeek,
  parseReplayWeek,
  removeMark,
  replayWeekUrl,
  type ReplayWeek,
  type RevealedLabel,
  revealWeek,
  parseWeekSummaries,
  WEEK_SUMMARIES_URL,
  parseEsaState,
  parseFetchProgress,
  parseFrameAt,
  parseOpenProgress,
  parsePlayhead,
  parseReplayStatus,
  parseStretches,
  parseTimeline,
  type Playhead,
  type ReplayKind,
  REPLAY_URL,
  SPEEDS,
  startFetch,
  type FetchProgress,
  type Stretch,
  valueAtUrl,
} from "./replayApi";
import { ReplayGlobe } from "./ReplayGlobe";
import { type PlotLabel, ReplayPlot } from "./ReplayPlot";
import {
  labelChip,
  markChip,
  scoreLine,
  channelText,
  elementSetLine,
  esaLine,
  intervalText,
  type OpenReplay,
  openStretchReplay,
  openWeekReplay,
  weekOptions,
  fetchLine,
  frameLines,
  nextPassStart,
  openLine,
  playheadView,
  readoutValue,
  stretchRow,
  timeAt,
  timelineView,
} from "./replayView";
import "./Replay.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";
import { useActsAs } from "../session/roles";

const STRETCHES_POLL_MS = 10_000;
const FETCH_POLL_MS = 2_000;
const OPEN_POLL_MS = 1_000;
const PLAYHEAD_POLL_MS = 1_000;
const MARKS_POLL_MS = 5_000;
/** An arrow key moves the playhead this fraction of the stretch. */
const KEY_STEP = 0.01;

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
  const isOperator = useActsAs("operator");
  const [deletions, setDeletions] = useState(0);
  const progress = usePoll(`${REPLAY_URL}/fetch`, FETCH_POLL_MS, parseFetchProgress);
  // A fetch that ends adds a stretch, and a deletion removes one: either reads the list again.
  const stretches = usePoll(`${REPLAY_URL}/stretches`, STRETCHES_POLL_MS, parseStretches, {
    refreshKey: `${progress.latest?.state}-${progress.latest?.stretch_id}-${deletions}`,
  });
  const open = usePoll(`${REPLAY_URL}/open`, OPEN_POLL_MS, parseOpenProgress);
  // Each kind of Replay keeps its own plots: CatSat's parameters mean nothing to an ESA week.
  const [plotted, setPlotted] = useState<Record<ReplayKind, string[]>>({
    catsat: [...FIRST_PLOTS_OF.catsat],
    esa: [...FIRST_PLOTS_OF.esa],
  });
  // A change answers with the new playhead at once; the poll catches up within a second.
  const [changed, setChanged] = useState<{ playhead: Playhead; atMs: number } | null>(null);
  const polled = usePoll(`${REPLAY_URL}/playhead`, PLAYHEAD_POLL_MS, parsePlayhead);
  const playhead =
    changed !== null && changed.atMs > polled.checkedAtMs - PLAYHEAD_POLL_MS
      ? changed.playhead
      : polled.latest;
  const openStretchRecord =
    open.latest?.state === "open" && open.latest.kind === "catsat"
      ? (stretches.latest?.find((each) => each.id === open.latest?.replay_id) ?? null)
      : null;
  const openReplay: OpenReplay | null =
    openStretchRecord !== null
      ? openStretchReplay(openStretchRecord)
      : open.latest?.state === "open" && open.latest.kind === "esa" && open.latest.replay_id
        ? openWeekReplay(open.latest.replay_id)
        : null;
  const playing = playhead?.at != null && playhead.state !== "none" ? playhead.at : null;
  const week = openReplay?.kind === "esa" ? openReplay.id : null;
  const [marksChanged, setMarksChanged] = useState(0);
  const weekRecord = usePoll(
    week === null ? null : replayWeekUrl(week),
    MARKS_POLL_MS,
    parseReplayWeek,
    { refreshKey: `${week}-${marksChanged}` },
  );
  const [draft, setDraft] = useState<Draft | null>(null);
  const revealedWeek =
    week !== null && weekRecord.latest?.week_start === week ? weekRecord.latest.revealed : null;
  const revealed = revealedWeek !== null;
  const marks =
    week !== null && weekRecord.latest?.week_start === week ? weekRecord.latest.marks : [];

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
        <NotesButton screen="replay" className="screen-notes-button" />
      </header>
      <RoleReason role="operator" />
      <div className="replay-layout">
        <div className="replay-column">
          <SourcesCard
            stretches={stretches}
            progress={progress}
            open={open.latest}
            onDeleted={() => setDeletions((each) => each + 1)}
          />
          {openReplay !== null && playing !== null && (
            <ReadoutsCard
              kind={openReplay.kind}
              stretch={openStretchRecord}
              atIso={playing}
              parameters={plotted[openReplay.kind]}
            />
          )}
          {week !== null && (
            <MarksCard
              week={week}
              marks={marks}
              revealed={revealed}
              lost={isLost(weekRecord)}
              revealedWeek={revealedWeek}
              draft={draft}
              onDraft={setDraft}
              onChanged={() => setMarksChanged((each) => each + 1)}
            />
          )}
          {openStretchRecord !== null && playing !== null && (
            <ReplayGlobe
              stretch={openStretchRecord}
              atIso={playing}
              onElementSetKept={() => setDeletions((each) => each + 1)}
            />
          )}
        </div>
        <div className="replay-column">
          {openReplay !== null && (
            <>
              <TimelineCard
                replay={openReplay}
                playhead={playhead}
                playheadLost={isLost(polled)}
                onChanged={(next) => setChanged({ playhead: next, atMs: Date.now() })}
              />
              <PlotsCard
                replay={openReplay}
                parameters={plotted[openReplay.kind]}
                onParametersChange={(next) =>
                  setPlotted((current) => ({ ...current, [openReplay.kind]: next }))
                }
                playheadMs={playing === null ? null : Date.parse(playing)}
                marks={[
                  ...marks.map((each) => ({
                    key: String(each.id),
                    startMs: Date.parse(each.start),
                    endMs: Date.parse(each.end),
                  })),
                  ...(draft === null
                    ? []
                    : [{ key: "draft", startMs: draft.startMs, endMs: draft.endMs }]),
                ]}
                labels={(revealedWeek?.labels ?? []).map((each, index) => ({
                  key: `${each.id}-${index}`,
                  startMs: Date.parse(each.start),
                  endMs: Date.parse(each.end),
                  category: each.category,
                }))}
                onMarked={
                  week === null || revealed || !isOperator
                    ? undefined
                    : (interval, channel) =>
                        setDraft({ id: null, ...interval, channel, plotChannel: channel, note: "" })
                }
              />
            </>
          )}
        </div>
      </div>
    </section>
  );
}

type TimelineCardProps = {
  replay: OpenReplay;
  playhead: Playhead | null;
  playheadLost: boolean;
  onChanged: (playhead: Playhead) => void;
};

function TimelineCard({ replay, playhead, playheadLost, onChanged }: TimelineCardProps) {
  // The playhead is one for everybody watching, so only an Operator moves it.
  const isOperator = useActsAs("operator");
  const timeline = usePoll(replay.timelineUrl, STRETCHES_POLL_MS, parseTimeline);
  const [problem, setProblem] = useState<string | null>(null);
  const [dragging, setDragging] = useState<number | null>(null);
  const strip = useRef<HTMLDivElement>(null);
  // The Pass a press started on: once the strip captures the pointer, the release lands on it.
  const pressedBar = useRef<string | null>(null);
  const view =
    timeline.latest === null
      ? null
      : timelineView(timeline.latest, replay.start, replay.end, replay.kind);
  const head = playheadView(playhead, replay.start, replay.end);
  const next =
    timeline.latest === null || playhead?.at == null
      ? null
      : nextPassStart(timeline.latest.heard, playhead.at);

  const change = async (request: Parameters<typeof changePlayhead>[0]) => {
    setProblem(null);
    try {
      onChanged(await changePlayhead(request));
    } catch (error) {
      setProblem((error as Error).message);
    }
  };
  const fractionAt = (clientX: number) => {
    const box = strip.current?.getBoundingClientRect();
    return box === undefined || box.width === 0 ? 0 : (clientX - box.left) / box.width;
  };
  const seekTo = (fraction: number) =>
    void change({ at: timeAt(fraction, replay.start, replay.end) });

  // Dragging moves the line under the pointer, and seeks once, where it is let go; a click on a
  // bar, with no drag, jumps to the start of that Pass.
  const pointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (head === null || !isOperator) return;
    pressedBar.current = (event.target as HTMLElement).dataset.start ?? null;
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(fractionAt(event.clientX));
  };
  const pointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (dragging !== null) setDragging(fractionAt(event.clientX));
  };
  const pointerUp = (event: PointerEvent<HTMLDivElement>) => {
    if (dragging === null) return;
    const fraction = fractionAt(event.clientX);
    setDragging(null);
    const barStart = pressedBar.current;
    if (barStart !== null && Math.abs(fraction - dragging) < 0.002) {
      void change({ at: barStart });
    } else {
      seekTo(fraction);
    }
  };
  const keyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (head === null || !isOperator) return;
    const step = { ArrowLeft: -KEY_STEP, ArrowRight: KEY_STEP }[event.key];
    if (step !== undefined) seekTo(head.fraction + step);
    else if (event.key === "Home") seekTo(0);
    else if (event.key === "End") seekTo(1);
    else return;
    event.preventDefault();
  };

  const lineAt = dragging ?? head?.fraction ?? null;
  const lineTime =
    dragging === null
      ? head?.time
      : playheadView(
          { state: "paused", at: timeAt(dragging, replay.start, replay.end), speed: 1 },
          replay.start,
          replay.end,
        )?.time;

  return (
    <section
      className={`surface card replay-timeline${isLost(timeline) || playheadLost ? " greyed" : ""}`}
      aria-labelledby="replay-timeline-title"
    >
      <div className="card-head">
        <h3 id="replay-timeline-title">Timeline</h3>
        <span className="muted">{replay.span}</span>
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
          <div className="replay-controls">
            <OnlyFor role="operator">
              <button
                type="button"
                className="icon-button replay-play"
                aria-label={head?.playing ? "Pause" : "Play"}
                disabled={head === null}
                onClick={() => void change({ playing: !head?.playing })}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  {head?.playing ? (
                    <>
                      <rect x="14" y="4" width="4" height="16" rx="1" />
                      <rect x="6" y="4" width="4" height="16" rx="1" />
                    </>
                  ) : (
                    <path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z" />
                  )}
                </svg>
              </button>
              <div className="replay-speeds" role="group" aria-label="Speed">
                {SPEEDS.map((speed) => (
                  <button
                    key={speed}
                    type="button"
                    className={`chip toggle${playhead?.speed === speed ? " info" : ""}`}
                    aria-pressed={playhead?.speed === speed}
                    disabled={head === null}
                    onClick={() => void change({ speed })}
                  >
                    {speed}×
                  </button>
                ))}
              </div>
              {replay.kind === "catsat" && (
                <button
                  type="button"
                  className="button small"
                  disabled={next === null}
                  onClick={() => next !== null && void change({ at: next })}
                >
                  Next Pass
                </button>
              )}
              <button
                type="button"
                className="button small"
                disabled={head === null}
                onClick={() => seekTo(0)}
              >
                Jump to start
              </button>
            </OnlyFor>
            {head !== null && (
              <span className="replay-playhead-time mono" role="status">
                {dragging === null ? `${head.time} · ${head.status}` : lineTime}
              </span>
            )}
          </div>
          <div
            ref={strip}
            className="replay-timeline-strip"
            onPointerDown={pointerDown}
            onPointerMove={pointerMove}
            onPointerUp={pointerUp}
            onPointerCancel={() => setDragging(null)}
          >
            <div role="list" aria-label="When anyone heard CatSat">
              {view.bars.map((bar) => (
                <span
                  key={bar.key}
                  role="listitem"
                  className="replay-timeline-bar"
                  data-start={bar.start}
                  style={{ left: `${bar.left * 100}%`, width: `${bar.width * 100}%` }}
                  title={bar.label}
                  aria-label={bar.label}
                />
              ))}
            </div>
            {lineAt !== null && (
              <div
                className="replay-playhead"
                style={{ left: `${lineAt * 100}%` }}
                role="slider"
                tabIndex={0}
                aria-label="Playhead"
                aria-disabled={!isOperator}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(lineAt * 100)}
                aria-valuetext={lineTime}
                onKeyDown={keyDown}
              />
            )}
          </div>
          <p className="muted replay-timeline-note">
            {view.count}
            {view.note !== null && ` · ${view.note}`}
          </p>
          {playhead?.state === "none" && (
            <p className="replay-reason">
              Yamcs has no Replay of this, as after a restart. Open it again to play it.
            </p>
          )}
          {problem !== null && <p className="replay-reason">{problem}</p>}
        </>
      )}
    </section>
  );
}

type PlotsCardProps = {
  replay: OpenReplay;
  parameters: string[];
  onParametersChange: (parameters: string[]) => void;
  playheadMs: number | null;
  marks: readonly { key: string; startMs: number; endMs: number }[];
  labels: readonly PlotLabel[];
  /** Called with a dragged interval and the plot's channel; absent where nothing can be marked. */
  onMarked?: (interval: { startMs: number; endMs: number }, channel: number | null) => void;
};

function PlotsCard({
  replay,
  parameters,
  onParametersChange,
  playheadMs,
  marks,
  labels,
  onMarked,
}: PlotsCardProps) {
  const startMs = Date.parse(replay.start);
  const endMs = Date.parse(replay.end);
  return (
    <section className="surface card replay-plots" aria-labelledby="replay-plots-title">
      <div className="card-head">
        <h3 id="replay-plots-title">Plots</h3>
        <span className="muted">
          {replay.kind === "catsat"
            ? "The whole stretch, at CatSat's onboard time; faint past the playhead"
            : "The whole week; faint past the playhead"}
        </span>
      </div>
      {parameters.map((parameter, index) => (
        <ReplayPlot
          key={index}
          kind={replay.kind}
          parameter={parameter}
          onParameterChange={(name) =>
            onParametersChange(parameters.map((each, at) => (at === index ? name : each)))
          }
          startMs={startMs}
          endMs={endMs}
          readKey={`${replay.kind}-${replay.id}`}
          playheadMs={playheadMs}
          marks={marks}
          labels={labels}
          onMarked={
            onMarked === undefined
              ? undefined
              : (interval) => onMarked(interval, channelOf(parameter))
          }
        />
      ))}
    </section>
  );
}

/** An ESA parameter's channel number: CHANNEL_12 is 12. */
function channelOf(parameter: string): number | null {
  const match = /^CHANNEL_(\d+)$/.exec(parameter);
  return match === null ? null : Number(match[1]);
}

/** A mark being drawn or edited: a new one has no id; `plotChannel` is the plot it came from. */
type Draft = {
  id: number | null;
  startMs: number;
  endMs: number;
  channel: number | null;
  plotChannel: number | null;
  note: string;
};

type MarksCardProps = {
  week: string;
  marks: readonly Mark[];
  revealed: boolean;
  revealedWeek: ReplayWeek["revealed"];
  lost: boolean;
  draft: Draft | null;
  onDraft: (draft: Draft | null) => void;
  onChanged: () => void;
};

/** S16's Marks card (ESA weeks): the mark form, and each mark with Edit and Remove. */
function MarksCard({
  week,
  marks,
  revealed,
  revealedWeek,
  lost,
  draft,
  onDraft,
  onChanged,
}: MarksCardProps) {
  const [problem, setProblem] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const noteId = useId();
  const run = async (action: () => Promise<void>) => {
    setProblem(null);
    try {
      await action();
      onDraft(null);
      onChanged();
    } catch (error) {
      setProblem((error as Error).message);
    }
  };
  const save = (each: Draft) => {
    const mark: MarkDraft = {
      start: new Date(each.startMs).toISOString(),
      end: new Date(each.endMs).toISOString(),
      channel: each.channel,
      note: each.note.trim(),
    };
    return run(() => (each.id === null ? addMark(week, mark) : editMark(week, each.id, mark)));
  };
  const channels = draft === null ? [] : [...new Set([draft.plotChannel, draft.channel])];

  return (
    <section
      className={`surface card replay-marks-card${lost ? " greyed" : ""}`}
      aria-labelledby="replay-marks-title"
    >
      <div className="card-head">
        <h3 id="replay-marks-title">Marks</h3>
        <span className="muted">{revealed ? "Revealed" : "Drag across a plot to mark"}</span>
      </div>
      {revealedWeek !== null && (
        <div className="replay-score">
          <p className="replay-score-line">{scoreLine(revealedWeek.score)}</p>
          <ul className="replay-label-list" aria-label="ESA's labels for the week">
            {revealedWeek.labels.map((each, index) => {
              const chip = labelChip(each.found);
              return (
                <li key={`${each.id}-${index}`}>
                  <span className={`replay-label-swatch ${categoryClass(each.category)}`} />
                  <span className="mono replay-mark-interval">
                    {intervalText(each.start, each.end)}
                  </span>
                  <span className="muted replay-mark-channel">
                    {each.category} · {channelText(each.channel)}
                  </span>
                  {chip !== null && <span className={`chip ${chip.tone}`}>{chip.text}</span>}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {draft !== null && !revealed && (
        <form
          className="replay-mark-form"
          onSubmit={(event) => {
            event.preventDefault();
            void save(draft);
          }}
        >
          <OnlyFor role="operator">
            <p className="mono replay-mark-interval">
              {intervalText(
                new Date(draft.startMs).toISOString(),
                new Date(draft.endMs).toISOString(),
              )}
            </p>
            <Select
              label="Channel"
              value={String(draft.channel ?? "any")}
              options={[
                { value: "any", label: "Any channel" },
                ...channels
                  .filter((each): each is number => each !== null)
                  .map((each) => ({ value: String(each), label: channelText(each) })),
              ]}
              onChange={(value) =>
                onDraft({ ...draft, channel: value === "any" ? null : Number(value) })
              }
            />
            <label htmlFor={noteId} className="field-label">
              Note
            </label>
            <textarea
              id={noteId}
              className="field-input"
              rows={2}
              value={draft.note}
              maxLength={2000}
              placeholder="What looks wrong here?"
              onChange={(event) => onDraft({ ...draft, note: event.target.value })}
            />
            <div className="replay-mark-actions">
              <button type="submit" className="button primary small">
                Save
              </button>
              <button type="button" className="button small" onClick={() => onDraft(null)}>
                Cancel
              </button>
            </div>
          </OnlyFor>
        </form>
      )}
      {marks.length === 0 ? (
        <p className="muted">No marks yet. Drag across a plot where something looks wrong.</p>
      ) : (
        <ul className="replay-mark-list">
          {marks.map((each) => (
            <li key={each.id}>
              <div>
                <span className="mono replay-mark-interval">
                  {intervalText(each.start, each.end)}
                </span>
                <span className="muted replay-mark-channel">{channelText(each.channel)}</span>
                {each.note !== "" && <span className="replay-mark-note">{each.note}</span>}
              </div>
              {(() => {
                const chip = markChip(each.hit);
                return chip === null ? null : (
                  <span className={`chip ${chip.tone}`}>{chip.text}</span>
                );
              })()}
              {!revealed && (
                <OnlyFor role="operator">
                  <span className="replay-stretch-actions">
                    <button
                      type="button"
                      className="button small"
                      onClick={() =>
                        onDraft({
                          id: each.id,
                          startMs: Date.parse(each.start),
                          endMs: Date.parse(each.end),
                          channel: each.channel,
                          plotChannel: each.channel,
                          note: each.note,
                        })
                      }
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="button small"
                      onClick={() => void run(() => removeMark(week, each.id))}
                    >
                      Remove
                    </button>
                  </span>
                </OnlyFor>
              )}
            </li>
          ))}
        </ul>
      )}
      {!revealed && (
        <div className="replay-reveal">
          <OnlyFor role="operator">
            <button type="button" className="button" onClick={() => setConfirming(true)}>
              Reveal
            </button>
          </OnlyFor>
        </div>
      )}
      {problem !== null && <p className="replay-reason">{problem}</p>}
      {confirming && (
        <ConfirmDialog
          title="Reveal the labels for this week?"
          confirm="Reveal"
          onCancel={() => setConfirming(false)}
          onConfirm={async () => {
            setConfirming(false);
            await run(() => revealWeek(week));
          }}
        >
          Your marks can&apos;t change afterwards.
          {marks.length === 0 && " You haven't marked anything."}
        </ConfirmDialog>
      )}
    </section>
  );
}

/** A label category's class: Anomaly red, Rare Event Accent, Communication Gap grey. */
function categoryClass(category: RevealedLabel["category"]): string {
  return { Anomaly: "anomaly", "Rare Event": "rare", "Communication Gap": "gap" }[category];
}

type ReadoutsCardProps = {
  kind: ReplayKind;
  /** The open CatSat stretch, for its Frame lines; null for an ESA week, which has no Frames. */
  stretch: Stretch | null;
  atIso: string;
  parameters: string[];
};

/** The playhead's readouts: each plotted value, and how the last Frame came down. */
function ReadoutsCard({ kind, stretch, atIso, parameters }: ReadoutsCardProps) {
  const frame = usePoll(
    stretch === null ? null : frameAtUrl(stretch.id, atIso),
    PLAYHEAD_POLL_MS,
    parseFrameAt,
  );
  const lines = frame.latest === null ? null : frameLines(frame.latest.frame);
  return (
    <section
      className={`surface card replay-readouts${stretch !== null && isLost(frame) ? " greyed" : ""}`}
      aria-labelledby="replay-readouts-title"
    >
      <div className="card-head">
        <h3 id="replay-readouts-title">At the playhead</h3>
      </div>
      <dl className="replay-readout-values">
        {parameters.map((name, index) => (
          <ReadoutRow key={index} kind={kind} name={name} atIso={atIso} />
        ))}
      </dl>
      {stretch !== null && (
        <div className="replay-readout-frame">
          {isLost(frame) ? (
            <p className="muted" role="status">
              The replay service isn&apos;t responding. Retrying.
            </p>
          ) : frame.latest === null ? (
            <Skeleton rows={2} />
          ) : lines === null ? (
            <p className="muted">No Frame yet in this stretch.</p>
          ) : (
            <>
              <p className="mono">{lines.times}</p>
              <p className="muted">{lines.station}</p>
            </>
          )}
          <p className="muted">{elementSetLine(stretch, atIso)}</p>
        </div>
      )}
    </section>
  );
}

function ReadoutRow({ kind, name, atIso }: { kind: ReplayKind; name: string; atIso: string }) {
  const value = usePoll(
    valueAtUrl(kind, name, Date.parse(atIso)),
    PLAYHEAD_POLL_MS,
    parseArchivePage,
  );
  const info = parameterInfo(kind, name);
  return (
    <div className={isLost(value) ? "greyed" : undefined}>
      <dt>{info.label}</dt>
      <dd className="mono">{isLost(value) ? "Retrying." : readoutValue(value.latest, info)}</dd>
    </div>
  );
}

/** The Sources card's ESA-ADB Mission 2 section: the dataset's state, and a week to open. */
function EsaSection({ open }: { open: OpenProgress | null }) {
  const esa = usePoll(`${REPLAY_URL}/esa`, STRETCHES_POLL_MS, parseEsaState);
  const summaries = usePoll(WEEK_SUMMARIES_URL, MARKS_POLL_MS, parseWeekSummaries);
  const [chosen, setChosen] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const weeks = esa.latest?.weeks ?? [];
  // The picker starts on the open week, or the first.
  const openWeekId = open?.kind === "esa" ? open.replay_id : null;
  const week =
    chosen ?? (openWeekId !== null && weeks.includes(openWeekId) ? openWeekId : weeks[0]) ?? null;
  const line = esaLine(esa.latest);
  const opening = open?.state === "opening";
  const isOpen = open?.kind === "esa" && open.replay_id === week && open.state === "open";

  const openNow = async () => {
    if (week === null) return;
    setProblem(null);
    try {
      await openWeek(week);
    } catch (error) {
      setProblem((error as Error).message);
    }
  };

  return (
    <div className={`replay-esa${isLost(esa) ? " greyed" : ""}`}>
      <h4 className="replay-source-name">ESA-ADB · Mission 2</h4>
      {esa.latest === null ? (
        isLost(esa) ? (
          <p className="muted" role="status">
            The replay service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={1} />
        )
      ) : (
        <>
          {line !== null && (
            <p
              className={esa.latest.state === "refused" ? "replay-reason" : "muted replay-esa-line"}
            >
              {line}
            </p>
          )}
          {esa.latest.state === "ready" && week !== null && (
            <div className="replay-week-picker">
              <Select
                label="Week"
                labelDisplay="hidden"
                value={week}
                options={weekOptions(weeks, summaries.latest ?? [])}
                onChange={setChosen}
              />
              <OnlyFor role="operator">
                <button
                  type="button"
                  className="button small"
                  disabled={opening}
                  aria-pressed={isOpen}
                  onClick={() => void openNow()}
                >
                  {isOpen ? "Open again" : "Open"}
                </button>
              </OnlyFor>
            </div>
          )}
          {problem !== null && <p className="replay-reason">{problem}</p>}
        </>
      )}
      <p className="replay-credit muted">ESA Anomaly Detection Benchmark, CC BY 3.0 IGO.</p>
    </div>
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
      className={`surface card replay-sources${lost ? " greyed" : ""}`}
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
                <OnlyFor role="operator">
                  <span className="replay-stretch-actions">
                    <button
                      type="button"
                      className="button small"
                      disabled={opening}
                      aria-pressed={
                        open?.kind === "catsat" &&
                        open.replay_id === stretch.id &&
                        open.state === "open"
                      }
                      onClick={() => void openNow(stretch)}
                    >
                      {open?.kind === "catsat" &&
                      open.replay_id === stretch.id &&
                      open.state === "open"
                        ? "Open again"
                        : "Open"}
                    </button>
                    <button
                      type="button"
                      className="button small"
                      disabled={opening && open?.replay_id === stretch.id}
                      onClick={() => setDeleting(stretch)}
                    >
                      Delete
                    </button>
                  </span>
                </OnlyFor>
              </li>
            );
          })}
        </ul>
      )}
      <div className="replay-fetch">
        <OnlyFor role="operator">
          <button
            type="button"
            className="button primary"
            disabled={noToken || fetching || status.latest === null}
            onClick={() => void fetchNow()}
          >
            Fetch the last 2 weeks of CatSat
          </button>
        </OnlyFor>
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
      <EsaSection open={open} />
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
