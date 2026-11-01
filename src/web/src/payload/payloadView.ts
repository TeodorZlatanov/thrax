import type { FileDownlink, Image, PayloadStore } from "./payloadApi";

/** "25 MB", "200 MB", "1.3 GB", "128 GB": decimal units, as the spacecraft model gives them. */
export function sizeText(bytes: number): string {
  if (bytes >= 1e9) return `${Number((bytes / 1e9).toFixed(1))} GB`;
  return `${Math.round(bytes / 1e6)} MB`;
}

/** "31 Oct 14:02:07 UTC", to the second. */
export function capturedText(iso: string): string {
  const day = new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  return `${day} ${new Date(iso).toISOString().slice(11, 19)} UTC`;
}

/** "42.70° N 23.32° E", or "Off the Earth" when -Z missed it. */
export function footprintText(image: Image): string {
  if (image.latitude_deg === null || image.longitude_deg === null) return "Off the Earth";
  const latitude = `${Math.abs(image.latitude_deg).toFixed(2)}° ${image.latitude_deg < 0 ? "S" : "N"}`;
  const longitude = `${Math.abs(image.longitude_deg).toFixed(2)}° ${image.longitude_deg < 0 ? "W" : "E"}`;
  return `${latitude} ${longitude}`;
}

/** The Images in a File Downlink still going: waiting, sending or paused between Passes. */
export function downlinking(downlinks: readonly FileDownlink[]): ReadonlySet<number> {
  return new Set(
    downlinks
      .filter((each) => ["queued", "sending", "paused"].includes(each.state))
      .flatMap((each) => (each.number === null ? [] : [each.number])),
  );
}

/** An Image's state chip: its words, and its tone. */
export function stateChip(
  image: Image,
  inDownlink: ReadonlySet<number>,
): { text: string; tone: "" | "info" | "nominal" } {
  if (image.state === "deleted") return { text: "Deleted", tone: "" };
  if (image.state === "downlinked") return { text: "Downlinked", tone: "nominal" };
  if (inDownlink.has(image.number)) return { text: "Downlinking", tone: "info" };
  return { text: "Onboard", tone: "info" };
}

const DOWNLINK_WORDS: Record<FileDownlink["state"], string> = {
  queued: "Queued",
  sending: "Sending",
  paused: "Paused until the next S-band Pass",
  completed: "Completed",
  failed: "Failed",
};

/** One row of the File Downlinks card. */
export type DownlinkRow = {
  id: string;
  file: string;
  fraction: number;
  /** "18 MB to come", or the size once it has all come. */
  remaining: string;
  state: string;
};

/** The File Downlinks card's rows, newest first, as the ops service gives them. */
export function downlinkRows(downlinks: readonly FileDownlink[]): DownlinkRow[] {
  return downlinks.map((each) => {
    const left = Math.max(each.bytes_total - each.bytes_received, 0);
    return {
      id: each.id,
      file: each.file_name,
      fraction: each.bytes_total > 0 ? Math.min(each.bytes_received / each.bytes_total, 1) : 0,
      remaining:
        each.state === "completed" ? sizeText(each.bytes_total) : `${sizeText(left)} to come`,
      state: DOWNLINK_WORDS[each.state],
    };
  });
}

/** How many Images were captured on the UTC day of `nowMs`. */
export function imagesToday(images: readonly Image[], nowMs: number): number {
  const today = new Date(nowMs).toISOString().slice(0, 10);
  return images.filter((image) => image.captured_at.slice(0, 10) === today).length;
}

/** The fill of the Payload Store as a whole percent, the way S8 and S15 show it. */
export function fillPercent(fillPct: number): string {
  return fillPct > 0 && fillPct < 1 ? "<1" : String(Math.round(fillPct));
}

/** The Payload Store's size in MB, which its Progress bar spans. */
export const PAYLOAD_STORE_MB = 128_000;

/** The Payload Store card's figures; null values before any Housekeeping came down. */
export type StoreView = {
  used: string | null;
  /** The Progress bar's fill from 0 to 1, and its tone past the WARN and ALARM limits. */
  fraction: number | null;
  tone: "" | "warning" | "alarm";
  files: string | null;
};

/** What the Payload Store card shows. */
export function storeView(store: PayloadStore): StoreView {
  const fill = store.fill_pct;
  return {
    used:
      store.used_mb === null
        ? null
        : `${sizeText(store.used_mb * 1e6)} of ${sizeText(PAYLOAD_STORE_MB * 1e6)}`,
    fraction: fill === null ? null : Math.min(Math.max(fill / 100, 0), 1),
    tone: fill === null || fill <= 80 ? "" : fill <= 95 ? "warning" : "alarm",
    files: store.files === null ? null : store.files.toLocaleString("en"),
  };
}

/** The typed confirmation before deleting Images: what it says, and what must be typed. */
export type DeleteConfirmation = { title: string; body: string; confirm: string; typed: string };

/**
 * The confirmation before PAYLOAD_DELETE of `chosen`. No Image can come down yet, so every one
 * is lost for good: one is confirmed by its file name, several by their count.
 */
export function deleteConfirmation(
  chosen: readonly Pick<Image, "file_name">[],
): DeleteConfirmation {
  if (chosen.length === 1) {
    return {
      title: "Delete an Image never downlinked?",
      body: `${chosen[0].file_name} was never downlinked. It will be lost.`,
      confirm: "Delete Image",
      typed: chosen[0].file_name,
    };
  }
  return {
    title: `Delete ${chosen.length} Images never downlinked?`,
    body: "None of them was downlinked. They will be lost.",
    confirm: `Delete ${chosen.length} Images`,
    typed: `DELETE ${chosen.length} IMAGES`,
  };
}

/** The file name of Image `number`, from the catalogue, or its number alone when it isn't there. */
export function imageName(images: readonly Image[], number: number): string {
  return (
    images.find((image) => image.number === number)?.file_name ??
    `IMG-${String(number).padStart(6, "0")}`
  );
}
