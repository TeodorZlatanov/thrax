import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import { isLost, usePoll } from "../polling/usePoll";
import { imagesUrl, parseImages, parsePayloadStore, payloadStoreUrl } from "./payloadApi";
import { capturedText, footprintText, sizeText, stateText, storeView } from "./payloadView";
import "./Payload.css";

const IMAGES_POLL_MS = 10_000;
const STORE_POLL_MS = 5000;

/** Lucide aperture, for the rail. */
export function ApertureIcon() {
  return (
    <>
      <circle cx="12" cy="12" r="10" />
      <path d="m14.31 8 5.74 9.94" />
      <path d="M9.69 8h11.48" />
      <path d="m7.38 12 5.74-9.94" />
      <path d="M9.69 16 3.95 6.06" />
      <path d="M14.31 16H2.83" />
      <path d="m16.62 12-5.74 9.94" />
    </>
  );
}

function Skeleton({ rows }: { rows: number }) {
  return (
    <div className="payload-skeleton" aria-busy="true">
      {Array.from({ length: rows }, (_, row) => (
        <span key={row} className="skeleton" />
      ))}
    </div>
  );
}

/** The Images card: the mission's catalogue, newest first. */
function ImagesCard() {
  const addresses = useMissionAddresses();
  const images = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  return (
    <section
      className={`glass card payload-images${isLost(images) ? " greyed" : ""}`}
      aria-labelledby="images-title"
    >
      <div className="card-head">
        <h3 id="images-title">Images</h3>
      </div>
      {images.latest === null ? (
        isLost(images) ? (
          <p className="muted" role="status">
            The ops service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={4} />
        )
      ) : images.latest.length === 0 ? (
        <p className="muted">No Images yet. Plan a capture, or send IMG_CAPTURE.</p>
      ) : (
        <div className="images-scroll">
          <table className="images-table">
            <thead>
              <tr>
                <th scope="col">Image</th>
                <th scope="col">Captured</th>
                <th scope="col">Bands</th>
                <th scope="col">Size</th>
                <th scope="col">Footprint</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>
              {images.latest.map((image) => (
                <tr key={image.number}>
                  <th scope="row" className="mono">
                    {image.file_name}
                  </th>
                  <td className="mono">{capturedText(image.captured_at)}</td>
                  <td>{image.bands}</td>
                  <td className="mono">{sizeText(image.size_bytes)}</td>
                  <td className="mono">{footprintText(image)}</td>
                  <td>
                    <span className={`chip${image.state === "onboard" ? " info" : ""}`}>
                      {stateText(image)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** The Payload Store card: its used space, its Images, and how fresh the file list is. */
function PayloadStoreCard() {
  const addresses = useMissionAddresses();
  const poll = usePoll(payloadStoreUrl(addresses), STORE_POLL_MS, parsePayloadStore, {
    refreshKey: addresses.mission,
  });
  const view = poll.latest === null ? null : storeView(poll.latest);
  return (
    <section
      className={`glass card payload-store${isLost(poll) ? " greyed" : ""}`}
      aria-labelledby="payload-store-title"
    >
      <div className="card-head">
        <h3 id="payload-store-title">Payload Store</h3>
      </div>
      {view === null ? (
        isLost(poll) ? (
          <p className="muted" role="status">
            The ops service isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={2} />
        )
      ) : (
        <>
          <p className="store-used mono">{view.used ?? "No Housekeeping yet"}</p>
          <span
            className={`progress-bar store-bar ${view.tone}`}
            role="meter"
            aria-label="Payload Store fill"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={view.fraction === null ? undefined : Math.round(view.fraction * 100)}
          >
            {view.fraction !== null && <i style={{ width: `${view.fraction * 100}%` }} />}
          </span>
          <dl className="store-values">
            <span>
              <dt>Images onboard</dt>
              <dd className="mono">{view.files ?? "No data"}</dd>
            </span>
            <span>
              <dt>File list</dt>
              <dd>No file list yet</dd>
            </span>
          </dl>
        </>
      )}
    </section>
  );
}

/** S15, Payload: the Images onboard and on the ground, and the Payload Store. */
export function Payload() {
  return (
    <section className="screen payload" aria-labelledby="payload-title">
      <header className="screen-head">
        <div>
          <h1 id="payload-title">Payload</h1>
          <p className="screen-line">The imager's Images, and where each one is</p>
        </div>
        <div className="actions">
          <NotesButton screen="payload" className="screen-notes-button" />
        </div>
      </header>
      <div className="payload-layout">
        <ImagesCard />
        <PayloadStoreCard />
      </div>
    </section>
  );
}
