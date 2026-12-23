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
  type FileDownlink,
  fileDownlinksUrl,
  type Image,
  imagesUrl,
  parseFileDownlinks,
  parseImages,
  parsePayloadStore,
  payloadStoreUrl,
  sentinelViewUrl,
} from "./payloadApi";
import { FS_DOWNLINK, PAYLOAD_DELETE, PAYLOAD_LIST, sendOrQueue } from "./payloadCommands";
import { type NextSbandPass, nextSbandPass, noSbandNow } from "./sband";
import {
  capturedText,
  deleteConfirmation,
  downlinking,
  downlinkRows,
  footprintText,
  sizeText,
  stateChip,
  storeView,
} from "./payloadView";
import { AreasOfInterestCard } from "./AreasOfInterestCard";
import { ImagingPlanCard } from "./ImagingPlanCard";
import { addCapture, type ImagingPlans, parsePlans, plansUrl } from "./plansApi";
import { QualityChips } from "./QualityChips";
import { viewStatus } from "./sentinelView";
import { SentinelViewDialog } from "./SentinelViewDialog";
import { Skeleton } from "./Skeleton";
import "./Payload.css";
import { OnlyFor, RoleReason } from "../session/OnlyFor";

const IMAGES_POLL_MS = 10_000;
const STORE_POLL_MS = 5000;
const DOWNLINKS_POLL_MS = 2000;
// A capture's outcome comes with its report at a Pass; the Draft changes only from here.
const PLANS_POLL_MS = 10_000;

/** The ids of the Imaging Opportunities the Draft captures. */
function plannedOpportunities(plans: ImagingPlans | null): ReadonlySet<string> {
  return new Set((plans?.draft.captures ?? []).map((capture) => capture.opportunity_id));
}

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

/** What a payload Command did: sent, waiting for a Pass, or refused, as a line under its button. */
function sentLine(contact: CommandingContactView, what: string): string {
  return contact.sendBlocked === null
    ? `${what} sent.`
    : `${what} waits for the next Pass${contact.nextUplink ? `: ${contact.nextUplink}` : ""}.`;
}

/** An Image's View button, or why it has no Sentinel-2 View; nothing before it comes down. */
function ViewCell({ image, onOpen }: { image: Image; onOpen: () => void }) {
  const status = viewStatus(image);
  if (status === null) return null;
  return (
    <span className="image-view">
      {"scene" in status ? (
        <button
          type="button"
          className="button small"
          onClick={onOpen}
          aria-label={`View the Sentinel-2 scene of ${image.file_name}`}
        >
          View
        </button>
      ) : (
        <span className="muted">{status.missing}</span>
      )}
    </span>
  );
}

type ImagesCardProps = {
  addresses: MissionAddresses;
  contact: CommandingContactView;
  /** The Images in a File Downlink still going. */
  inDownlink: ReadonlySet<number>;
  onOpenImage: (image: Image) => void;
};

/** The Images card: the catalogue, newest first, with Downlink and Delete for chosen Images. */
function ImagesCard({ addresses, contact, inDownlink, onOpenImage }: ImagesCardProps) {
  const images = usePoll(imagesUrl(addresses), IMAGES_POLL_MS, parseImages, {
    refreshKey: addresses.mission,
  });
  const [chosen, setChosen] = useState<ReadonlySet<number>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [line, setLine] = useState<string | null>(null);
  const [viewing, setViewing] = useState<Image | null>(null);
  const viewed = viewing?.sentinel_view?.scene ?? null;
  const onboard = (images.latest ?? []).filter((image) => image.state !== "deleted");
  const chosenImages = onboard.filter((image) => chosen.has(image.number));
  // An Image in a File Downlink keeps its file until the transfer ends: the spacecraft refuses.
  const toDelete = chosenImages.filter((image) => !inDownlink.has(image.number));
  const held = chosenImages.filter((image) => inDownlink.has(image.number));
  const confirmation = deleteConfirmation(toDelete);

  const toDownlink = chosenImages.filter((image) => !inDownlink.has(image.number));

  const downlink = async () => {
    const sendNow = contact.sendBlocked === null;
    try {
      for (const image of toDownlink) {
        await sendOrQueue(addresses, FS_DOWNLINK, { image_number: String(image.number) }, sendNow);
      }
      setLine(sentLine(contact, toDownlink.length === 1 ? "FS_DOWNLINK" : "Each FS_DOWNLINK"));
      setChosen(new Set());
    } catch (error) {
      setLine((error as Error).message);
    }
  };

  const remove = async () => {
    setConfirming(false);
    const sendNow = contact.sendBlocked === null;
    try {
      for (const image of toDelete) {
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
      className={`surface card payload-images${isLost(images) ? " greyed" : ""}`}
      aria-labelledby="images-title"
    >
      <div className="card-head">
        <h3 id="images-title">Images</h3>
        <OnlyFor role="operator">
          <button
            type="button"
            className="button small"
            disabled={toDownlink.length === 0}
            onClick={() => void downlink()}
          >
            Downlink{toDownlink.length > 1 ? ` ${toDownlink.length}` : ""}
          </button>
          <button
            type="button"
            className="button small"
            disabled={toDelete.length === 0}
            onClick={() => setConfirming(true)}
          >
            Delete{toDelete.length > 1 ? ` ${toDelete.length}` : ""}
          </button>
        </OnlyFor>
      </div>
      {held.length > 0 && (
        <p className="muted" role="status">
          In a File Downlink: {held.map((image) => image.file_name).join(", ")}. It can be deleted
          once its transfer ends.
        </p>
      )}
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
                <th scope="col">Quality</th>
                <th scope="col">State</th>
              </tr>
            </thead>
            <tbody>
              {images.latest.map((image) => (
                <tr key={image.number}>
                  <td>
                    {image.state !== "deleted" && (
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
                  <td className="mono image-footprint">{footprintText(image)}</td>
                  <td>
                    <QualityChips image={image} />
                  </td>
                  <td>
                    <span className={`chip ${stateChip(image, inDownlink).tone}`}>
                      {stateChip(image, inDownlink).text}
                    </span>
                    <ViewCell image={image} onOpen={() => setViewing(image)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {viewing && viewed && (
        <SentinelViewDialog
          image={viewing}
          scene={viewed}
          pictureUrl={sentinelViewUrl(addresses, viewing.number)}
          onClose={() => setViewing(null)}
        />
      )}
      {confirming && toDelete.length > 0 && (
        <ConfirmDialog
          to={addresses.spacecraft}
          title={confirmation.title}
          confirm={confirmation.confirm}
          typed={confirmation.typed ?? undefined}
          onConfirm={() => void remove()}
          onCancel={() => setConfirming(false)}
        >
          <p>{confirmation.body}</p>
          {toDelete.length > 1 && (
            <ul className="delete-list mono">
              {toDelete.map((image) => (
                <li key={image.number}>{image.file_name}</li>
              ))}
            </ul>
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}

type FileDownlinksCardProps = {
  poll: Poll<FileDownlink[]>;
  next: NextSbandPass | null;
  /** Why no S-band comes down in the Pass going on, or null. */
  noSband: string | null;
};

/** The File Downlinks card: each transfer's progress, what is still to come, and its state. */
function FileDownlinksCard({ poll, next, noSband }: FileDownlinksCardProps) {
  return (
    <section
      className={`surface card file-downlinks${isLost(poll) ? " greyed" : ""}`}
      aria-labelledby="file-downlinks-title"
    >
      <div className="card-head">
        <h3 id="file-downlinks-title">File Downlinks</h3>
      </div>
      {poll.latest === null ? (
        isLost(poll) ? (
          <p className="muted" role="status">
            Yamcs isn&apos;t responding. Retrying.
          </p>
        ) : (
          <Skeleton rows={2} />
        )
      ) : poll.latest.length === 0 ? (
        <p className="muted">No File Downlinks yet. Choose Images and click Downlink.</p>
      ) : (
        <ul className="downlink-rows">
          {downlinkRows(poll.latest).map((row) => (
            <li key={row.id}>
              <span className="downlink-head">
                <span className="mono">{row.file}</span>
                <span className="muted">{row.state}</span>
              </span>
              <span
                className="progress-bar"
                role="meter"
                aria-label={`${row.file} received`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(row.fraction * 100)}
              >
                <i style={{ width: `${row.fraction * 100}%` }} />
              </span>
              <span className="muted mono downlink-left">{row.remaining}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="downlink-pass">
        {next === null ? (
          "No S-band Pass in the next 24 hours"
        ) : next.now ? (
          <>S-band Pass now · {next.station}</>
        ) : (
          <>
            Next S-band Pass · {next.station} <span className="mono">{next.aos}</span>,{" "}
            {next.countdown}
          </>
        )}
      </p>
      {noSband && (
        <p className="downlink-reason" role="status">
          No S-band in this Pass: {noSband}
        </p>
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
      className={`surface card payload-store${isLost(poll) ? " greyed" : ""}`}
      aria-labelledby="payload-store-title"
    >
      <div className="card-head">
        <h3 id="payload-store-title">Payload Store</h3>
        <OnlyFor role="operator">
          <button type="button" className="button small" onClick={() => void refresh()}>
            Refresh
          </button>
        </OnlyFor>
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

/** S15, Payload: the Active spacecraft's imager, or that it carries none. */
export function Payload(props: PayloadProps) {
  const { name, hasImager } = useMissionAddresses().spacecraft;
  if (hasImager) return <ImagerScreen {...props} />;
  return (
    <section className="screen payload" aria-labelledby="payload-title">
      <header className="screen-head">
        <div>
          <h1 id="payload-title">Payload</h1>
          <p className="screen-line">No imager</p>
        </div>
      </header>
      <section className="surface card">
        <p className="empty-state">
          {name} carries no imager, as its Real Counterpart carries none that is published. It takes
          no Images and has no Payload Store.
        </p>
      </section>
    </section>
  );
}

/** The Images onboard and on the ground, the Imaging Plan and the Payload Store. */
function ImagerScreen({ passes, stations, contact, nowMs, onOpenImage }: PayloadProps) {
  const addresses = useMissionAddresses();
  const downlinks = usePoll(fileDownlinksUrl(addresses), DOWNLINKS_POLL_MS, parseFileDownlinks, {
    refreshKey: addresses.mission,
  });
  const [plansVersion, setPlansVersion] = useState(0);
  const plans = usePoll(plansUrl(addresses), PLANS_POLL_MS, parsePlans, {
    refreshKey: `${addresses.mission}:${plansVersion}`,
  });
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
      <RoleReason role="operator" />
      {/* Two columns, each stacking its cards, so a tall card on one side leaves no gap on the
          other. */}
      <div className="payload-layout">
        <div className="payload-column">
          <AreasOfInterestCard
            addresses={addresses}
            nowMs={nowMs}
            planned={plannedOpportunities(plans.latest)}
            onAdd={async (opportunityId, bands) => {
              try {
                await addCapture(addresses, opportunityId, bands);
              } finally {
                setPlansVersion((version) => version + 1);
              }
            }}
          />
          <ImagesCard
            addresses={addresses}
            contact={view}
            inDownlink={downlinking(downlinks.latest ?? [])}
            onOpenImage={onOpenImage}
          />
        </div>
        <div className="payload-column">
          <ImagingPlanCard
            addresses={addresses}
            plans={plans}
            contact={view}
            nowMs={nowMs}
            onChanged={() => setPlansVersion((version) => version + 1)}
          />
          <FileDownlinksCard
            poll={downlinks}
            next={nextSbandPass(passes, stations, nowMs)}
            noSband={noSbandNow(contact.latest)}
          />
          <PayloadStoreCard addresses={addresses} contact={view} />
        </div>
      </div>
    </section>
  );
}
