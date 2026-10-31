import { useState } from "react";

import { commandingContactView, type CommandingContactView } from "../commanding/commandingView";
import { ConfirmDialog } from "../controls/ConfirmDialog";
import type { MissionAddresses } from "../mission/missionAddresses";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import { NotesButton } from "../notes/NotesButton";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import type { PassesAnswer } from "../passes/passesApi";
import { isLost, type Poll, usePoll } from "../polling/usePoll";
import type { Contact } from "../telemetry/contactApi";
import {
  type Image,
  imagesUrl,
  parseImages,
  parsePayloadStore,
  payloadStoreUrl,
} from "./payloadApi";
import { PAYLOAD_DELETE, PAYLOAD_LIST, sendOrQueue } from "./payloadCommands";
import {
  capturedText,
  deleteConfirmation,
  footprintText,
  sizeText,
  stateText,
  storeView,
} from "./payloadView";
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

/** What a payload Command did: sent, waiting for a Pass, or refused, as a line under its button. */
function sentLine(contact: CommandingContactView, what: string): string {
  return contact.sendBlocked === null
    ? `${what} sent.`
    : `${what} waits for the next Pass${contact.nextUplink ? `: ${contact.nextUplink}` : ""}.`;
}

type ImagesCardProps = {
  addresses: MissionAddresses;
  contact: CommandingContactView;
  onOpenImage: (image: Image) => void;
};

/** The Images card: the mission's catalogue, newest first, with Delete for chosen Images. */
function ImagesCard({ addresses, contact, onOpenImage }: ImagesCardProps) {
  const images = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  const [chosen, setChosen] = useState<ReadonlySet<number>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [line, setLine] = useState<string | null>(null);
  const onboard = (images.latest ?? []).filter((image) => image.state === "onboard");
  const chosenImages = onboard.filter((image) => chosen.has(image.number));
  const confirmation = deleteConfirmation(chosenImages);

  const remove = async () => {
    setConfirming(false);
    const sendNow = contact.sendBlocked === null;
    try {
      for (const image of chosenImages) {
        await sendOrQueue(
          addresses,
          PAYLOAD_DELETE,
          { image_number: String(image.number) },
          sendNow,
        );
      }
      setLine(
        sentLine(contact, chosenImages.length === 1 ? "PAYLOAD_DELETE" : "Each PAYLOAD_DELETE"),
      );
      setChosen(new Set());
    } catch (error) {
      setLine((error as Error).message);
    }
  };

  return (
    <section
      className={`glass card payload-images${isLost(images) ? " greyed" : ""}`}
      aria-labelledby="images-title"
    >
      <div className="card-head">
        <h3 id="images-title">Images</h3>
        <button
          type="button"
          className="button small"
          disabled={chosenImages.length === 0}
          onClick={() => setConfirming(true)}
        >
          Delete{chosenImages.length > 1 ? ` ${chosenImages.length}` : ""}
        </button>
      </div>
      {line && (
        <p className="muted" role="status">
          {line}
        </p>
      )}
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
                <th scope="col">
                  <span className="visually-hidden">Choose</span>
                </th>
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
                  <td>
                    {image.state === "onboard" && (
                      <input
                        type="checkbox"
                        aria-label={`Choose ${image.file_name}`}
                        checked={chosen.has(image.number)}
                        onChange={(event) => {
                          const next = new Set(chosen);
                          if (event.target.checked) next.add(image.number);
                          else next.delete(image.number);
                          setChosen(next);
                        }}
                      />
                    )}
                  </td>
                  <th scope="row" className="mono">
                    {image.latitude_deg === null ? (
                      image.file_name
                    ) : (
                      <button
                        type="button"
                        className="image-link"
                        onClick={() => onOpenImage(image)}
                        aria-label={`${image.file_name}: show its footprint on the globe`}
                      >
                        {image.file_name}
                      </button>
                    )}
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
      {confirming && chosenImages.length > 0 && (
        <ConfirmDialog
          title={confirmation.title}
          confirm={confirmation.confirm}
          typed={confirmation.typed}
          onConfirm={() => void remove()}
          onCancel={() => setConfirming(false)}
        >
          <p>{confirmation.body}</p>
          {chosenImages.length > 1 && (
            <ul className="delete-list mono">
              {chosenImages.map((image) => (
                <li key={image.number}>{image.file_name}</li>
              ))}
            </ul>
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}

type PayloadStoreCardProps = { addresses: MissionAddresses; contact: CommandingContactView };

/** The Payload Store card: its used space, its Images, and how fresh the file list is. */
function PayloadStoreCard({ addresses, contact }: PayloadStoreCardProps) {
  const poll = usePoll(payloadStoreUrl(addresses), STORE_POLL_MS, parsePayloadStore, {
    refreshKey: addresses.mission,
  });
  const [line, setLine] = useState<string | null>(null);
  const view = poll.latest === null ? null : storeView(poll.latest);
  const fileListAt = poll.latest?.file_list_at ?? null;

  const refresh = async () => {
    try {
      await sendOrQueue(addresses, PAYLOAD_LIST, {}, contact.sendBlocked === null);
      setLine(sentLine(contact, "PAYLOAD_LIST"));
    } catch (error) {
      setLine((error as Error).message);
    }
  };

  return (
    <section
      className={`glass card payload-store${isLost(poll) ? " greyed" : ""}`}
      aria-labelledby="payload-store-title"
    >
      <div className="card-head">
        <h3 id="payload-store-title">Payload Store</h3>
        <button type="button" className="button small" onClick={() => void refresh()}>
          Refresh
        </button>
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
              <dd className={fileListAt === null ? undefined : "mono"}>
                {fileListAt === null ? "No file list yet" : capturedText(fileListAt)}
              </dd>
            </span>
          </dl>
        </>
      )}
      {line && (
        <p className="muted store-line" role="status">
          {line}
        </p>
      )}
    </section>
  );
}

type PayloadProps = {
  passes: PassesAnswer | null;
  stations: readonly GroundStation[];
  /** The Ground Station Emulator's `/contact` poll. */
  contact: Poll<Contact>;
  nowMs: number;
  /** Open the globe with an Image's footprint in view. */
  onOpenImage: (image: Image) => void;
};

/** S15, Payload: the Images onboard and on the ground, and the Payload Store. */
export function Payload({ passes, stations, contact, nowMs, onOpenImage }: PayloadProps) {
  const addresses = useMissionAddresses();
  const view = commandingContactView({
    contact: contact.latest,
    contactLost: isLost(contact),
    yamcsLost: false,
    passes,
    stations,
    nowMs,
  });
  return (
    <section className="screen payload" aria-labelledby="payload-title">
      <header className="screen-head">
        <div>
          <h1 id="payload-title">Payload</h1>
          <p className="screen-line">{view.line}</p>
        </div>
        <div className="actions">
          <NotesButton screen="payload" className="screen-notes-button" />
        </div>
      </header>
      <div className="payload-layout">
        <ImagesCard addresses={addresses} contact={view} onOpenImage={onOpenImage} />
        <PayloadStoreCard addresses={addresses} contact={view} />
      </div>
    </section>
  );
}
