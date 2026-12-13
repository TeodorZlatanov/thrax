import type { Image } from "./payloadApi";
import { cloudCoverText, qualityChips } from "./payloadView";

/** An Image's cloud cover and what is wrong with it, as the table and its View's dialog show them. */
export function QualityChips({ image }: { image: Image }) {
  const cloudCover = cloudCoverText(image);
  return (
    <span className="image-chips">
      {cloudCover !== "" && (
        <span className={image.cloud_cover_pct === null ? "cloud-cover muted" : "cloud-cover"}>
          {cloudCover}
        </span>
      )}
      {qualityChips(image).map((flag) => (
        <span key={flag} className="chip warning">
          {flag}
        </span>
      ))}
    </span>
  );
}
