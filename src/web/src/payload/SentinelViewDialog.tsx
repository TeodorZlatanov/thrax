import { useRef, useState } from "react";

import { ModalDialog } from "../controls/ModalDialog";
import { useMissionAddresses } from "../mission/useMissionAddresses";
import type { Image, ViewedScene } from "./payloadApi";
import { QualityChips } from "./QualityChips";
import { viewCaption } from "./sentinelView";
import "./SentinelViewDialog.css";

type SentinelViewDialogProps = {
  image: Image;
  scene: ViewedScene;
  pictureUrl: string;
  onClose: () => void;
};

/**
 * An Image's Sentinel-2 View. What keeps it honest is always on show under the picture: whose
 * scene it is, from when, how fine, and what the Image's own quality was.
 */
export function SentinelViewDialog({ image, scene, pictureUrl, onClose }: SentinelViewDialogProps) {
  const close = useRef<HTMLButtonElement>(null);
  const [picture, setPicture] = useState<"loading" | "shown" | "failed">("loading");
  const { spacecraft } = useMissionAddresses();
  const caption = viewCaption(image, scene, spacecraft.model);
  return (
    <ModalDialog
      title={image.file_name}
      onClose={onClose}
      initialFocus={close}
      className="sentinel-view"
    >
      <button ref={close} type="button" className="button small view-close" onClick={onClose}>
        Close
      </button>
      <div className="view-picture" aria-busy={picture === "loading"}>
        {picture === "failed" ? (
          <p role="alert">Couldn&apos;t load the View. Close it and try again.</p>
        ) : (
          <>
            {picture === "loading" && <span className="skeleton" />}
            <img
              src={pictureUrl}
              alt={caption.alternative}
              onLoad={() => setPicture("shown")}
              onError={() => setPicture("failed")}
            />
          </>
        )}
      </div>
      <p className="view-taken">{caption.taken}</p>
      <div className="view-details">
        <p>{caption.resolution}</p>
        <p>
          Not taken by {spacecraft.name}: a real scene of the same ground, standing in for the
          Image.
        </p>
      </div>
      <QualityChips image={image} />
      <p className="view-notice muted">{caption.notice}</p>
    </ModalDialog>
  );
}
