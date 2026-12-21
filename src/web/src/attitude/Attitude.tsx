import { useRef, useState } from "react";

import { useSimClock } from "../clock/useSimClock";
import { useCommandHistory } from "../commanding/useCommandHistory";
import type { EclipsesAnswer } from "../eclipses/eclipsesApi";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { type GreyingContext, usablePasses } from "../passes/passGreying";
import { passStatus } from "../passes/passStatus";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import { besides, type CameraName, camerasOf } from "../spacecraftView/cameras";
import { halfSwathShare } from "../spacecraftView/imagerView";
import {
  DrawingLine,
  PictureAnnouncement,
  ProblemLine,
  StateLine,
} from "../spacecraftView/PictureWords";
import { SceneCanvas } from "../spacecraftView/SceneCanvas";
import type { GroundState } from "../spacecraftView/scene/groundPictures";
import { useDrawing } from "../spacecraftView/useDrawing";
import { useSpacecraftPicture } from "../spacecraftView/useSpacecraftPicture";
import { parsePassLog, passLogUrl } from "../stations/passLogApi";
import type { Contact } from "../telemetry/contactApi";
import { readCameraPreference, saveCameraPreference } from "./cameraPreference";
import { DialFigure } from "./DialFigure";
import { dialsOf } from "./dials";
import { GroundSource, ImagerWords } from "./ImagerWords";
import { passLine } from "./passLine";
import { PassLineBar } from "./PassLineBar";
import "./Attitude.css";

// A Pass is logged at its LOS, when the line starts again from it.
const PASS_LOG_POLL_MS = 5000;
const LIFT = 0.04;

type AttitudeProps = {
  passes: Poll<PassesAnswer>;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  /** The coming eclipses, and those of the last 24 hours. */
  eclipses: readonly (EclipsesAnswer | null)[];
  greying: GreyingContext;
  nowMs: number;
  /** Open Commanding on this Command's row. */
  onOpenCommand: (id: string) => void;
  onOpenCommanding: () => void;
};

/** The Attitude screen (S18): the spacecraft over the Earth, through a whole Pass. */
export function Attitude({
  passes,
  stations,
  contact,
  eclipses,
  greying,
  nowMs,
  onOpenCommand,
  onOpenCommanding,
}: AttitudeProps) {
  const addresses = useMissionAddresses();
  const { rows } = useCommandHistory(nowMs);
  const usable =
    passes.latest?.kind === "passes" ? usablePasses(passes.latest.passes, greying) : [];
  const view = useSpacecraftPicture({
    passes: passes.latest,
    stations,
    contact,
    history: rows,
    chosen: null,
    nowMs,
  });
  const clock = useSimClock();
  const speed =
    clock.status === "live" && clock.reading.mode === "scenario" ? clock.reading.speed_in_force : 1;
  // A Scenario at speed has its next Pass in a fraction of the time.
  const logEveryMs = Math.max(1000, PASS_LOG_POLL_MS / Math.max(1, speed));
  const passLog = usePoll(`${passLogUrl(addresses)}?limit=1`, logEveryMs, parsePassLog);
  const last = passLog.latest?.[0];
  const line = passLine({
    passes: usable,
    lastPass: last ? { stationName: last.station_name, losMs: Date.parse(last.los) } : null,
    eclipses: eclipses.flatMap((answer) => (answer?.kind === "eclipses" ? answer.eclipses : [])),
    history: rows,
    stationNames: new Map(stations.map((station) => [station.id, station.name])),
    heardBy: isLost(contact) ? null : (contact.latest?.prime ?? null),
    nowMs,
  });

  const { drawing, setDrawing, attempt, retry } = useDrawing();
  const [chosen, setChosen] = useState<CameraName>(readCameraPreference);
  const { model } = addresses.spacecraft;
  const cameras = camerasOf(addresses.spacecraft);
  // The choice stays for the next spacecraft that has an imager.
  const camera = cameras.find(({ name }) => name === chosen)?.name ?? "around";
  const [ground, setGround] = useState<GroundState>("loading");
  const choose = (name: CameraName) => {
    setChosen(name);
    saveCameraPreference(name);
  };
  const small = useRef<HTMLCanvasElement>(null);
  const other = besides(camera);
  const { picture } = view;
  return (
    <section className={`attitude ${camera}`} aria-labelledby="attitude-title">
      <h1 id="attitude-title" className="visually-hidden">
        Attitude
      </h1>
      <SceneCanvas
        key={attempt}
        view={view}
        drawing={drawing}
        onDrawing={setDrawing}
        camera={camera}
        small={{ canvas: small, camera: other.name }}
        lift={camera === "around" ? LIFT : 0}
        takesFocus={attempt > 0}
        onGround={setGround}
      />
      {camera === "imager" && view.imager && (
        <>
          <ImagerWords
            imager={view.imager}
            halfSwathShare={halfSwathShare(model)}
            onOpenCommanding={onOpenCommanding}
          />
          {ground !== "none" && view.imager.kind !== "unknown" && <GroundSource ground={ground} />}
        </>
      )}
      <div className="attitude-words" data-over-scene>
        <StateLine view={view} />
        <p className="attitude-headline">{picture?.headline ?? "Waiting for the first data"}</p>
        <p className="attitude-detail">{picture?.detail}</p>
        <ProblemLine problem={view.problem} />
        <DrawingLine drawing={drawing} onRetry={retry} />
      </div>
      <div className="attitude-cameras" data-over-scene>
        <NotesButton screen="attitude" className="attitude-notes" />
        <div className="camera-choice" role="group" aria-label="Camera">
          {cameras.map(({ name, label }) => (
            <button
              key={name}
              type="button"
              aria-pressed={name === camera}
              onClick={() => choose(name)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <button
        type="button"
        className="attitude-small"
        aria-label={`Swap to ${other.label}`}
        onClick={() => choose(other.name)}
        data-over-scene
      >
        <canvas ref={small} aria-hidden="true" />
        <span aria-hidden="true">{other.label}</span>
      </button>
      <div className="attitude-foot">
        <PassLineBar
          line={line}
          missing={passStatus(passes.latest, isLost(passes), nowMs, stations, greying).lead}
          greyed={isLost(passes)}
          onOpenCommand={onOpenCommand}
        />
        <div className="dials" data-over-scene>
          {picture &&
            dialsOf(picture, view.shape?.solarGenerationW ?? null).map((dial) => (
              <DialFigure key={dial.name} dial={dial} />
            ))}
        </div>
      </div>
      <PictureAnnouncement view={view} />
    </section>
  );
}
