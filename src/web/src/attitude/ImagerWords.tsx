import type { ImagerView } from "../spacecraftView/imagerView";
import type { GroundState } from "../spacecraftView/scene/groundPictures";

const ACKNOWLEDGEMENT =
  "We acknowledge the use of imagery provided by services from NASA's Global Imagery Browse Services (GIBS), part of NASA's Earth Science Data and Information System (ESDIS).";

type ImagerWordsProps = {
  imager: ImagerView;
  /** Half the swath as a share of the picture's height: the words stand under its square. */
  halfSwathShare: number;
  onOpenCommanding: () => void;
};

/** Under the square: the place at its centre and the scene, or why there is none. */
export function ImagerWords({ imager, halfSwathShare, onOpenCommanding }: ImagerWordsProps) {
  // Clear of the short lines round the square, and of the N, which can stand under it.
  const top = `calc(${(50 + halfSwathShare * 100).toFixed(2)}% + 58px)`;
  return (
    <div className="imager-words" style={{ top }} data-over-scene>
      {imager.kind === "unknown" && <p>Where the imager looks isn&apos;t known</p>}
      {imager.kind === "space" && (
        <>
          <p>The imager is looking at space</p>
          {imager.toGoDeg !== null && (
            <p className="imager-scene">Turning to the Earth, {imager.toGoDeg.toFixed(0)}° to go</p>
          )}
          {imager.needsCommand && (
            <p className="imager-scene">
              Send ADCS_MODE NADIR to turn it to the Earth.{" "}
              <button type="button" className="text-link" onClick={onOpenCommanding}>
                Open Commanding
              </button>
            </p>
          )}
        </>
      )}
      {imager.kind === "ground" && (
        <>
          <p className="mono imager-place">{imager.place}</p>
          <p className="imager-scene">{imager.scene}</p>
          {imager.warning && <p className="imager-warning">{imager.warning}</p>}
        </>
      )}
    </div>
  );
}

/** Why the drawn map stands where a picture should; null while there is one, or one is coming. */
function missingGround(ground: GroundState): string | null {
  if (ground === "no-nasa") return "No ground picture here: NASA GIBS isn't answering.";
  if (ground === "no-ops") return "No ground picture here: Thrax isn't answering. Retrying.";
  return null;
}

/** Whose pictures of the ground these are, and that they aren't what the imager sees. */
export function GroundSource({ ground }: { ground: GroundState }) {
  const missing = missingGround(ground);
  return (
    <div className="ground-source" data-over-scene>
      {missing && (
        <p className="ground-missing" role="status">
          {missing}
        </p>
      )}
      <p>Ground: NASA GIBS, Blue Marble. Not what the imager sees now</p>
      <p>{ACKNOWLEDGEMENT}</p>
    </div>
  );
}
