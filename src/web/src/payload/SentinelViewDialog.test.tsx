import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Image } from "./payloadApi";
import { SentinelViewDialog } from "./SentinelViewDialog";

const IMAGE: Image = {
  number: 42,
  file_name: "IMG-000042-PAN",
  captured_at: "2026-11-30T14:02:07Z",
  size_bytes: 25_000_000,
  bands: "PAN",
  latitude_deg: 42.7,
  longitude_deg: 23.32,
  slant_range_km: 516.7,
  heading_deg: 192,
  body_rate_deg_s: 0.06,
  pointing_error_deg: 0.05,
  adcs_mode: "TARGET",
  state: "downlinked",
  deleted_at: null,
  downlinked_at: "2026-11-30T14:40:00Z",
  bucket_object: "payload/IMG-000042-PAN",
  off_nadir_deg: 4.1,
  rate_error_deg_s: 0.06,
  beyond_off_nadir_limit: false,
  blurred: true,
  off_target: false,
  too_dark: false,
  cloud_cover_pct: 34,
  sentinel_view: null,
};
const SCENE = { id: "S2A_T34TFN", at: "2026-11-20T09:28:43Z", metres_per_pixel: 10 };

// jsdom has no modal dialogs, so these stand in for the browser's.
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.open = false;
  });
});
afterEach(cleanup);

function Opener() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        View
      </button>
      {open && (
        <SentinelViewDialog
          image={IMAGE}
          scene={SCENE}
          pictureUrl="/view.webp"
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

function openView() {
  render(<Opener />);
  const opener = screen.getByRole("button", { name: "View" });
  opener.focus();
  fireEvent.click(opener);
  return { opener, dialog: screen.getByRole("dialog", { name: "IMG-000042-PAN" }) };
}

describe("the Sentinel-2 View's dialog", () => {
  it("shows what keeps the View honest while the picture still loads", () => {
    const { dialog } = openView();

    expect(dialog.querySelector(".skeleton")).not.toBeNull();
    expect(dialog.textContent).toContain("20 Nov 2026 09:28 UTC · 10 days before this Image");
    expect(dialog.textContent).toContain("10 m a pixel. The imager's GSD here: 4.9 m.");
    expect(dialog.textContent).toContain("Not taken by BALKAN-2-SIM");
    expect(dialog.textContent).toContain("34% cloud");
    expect(dialog.textContent).toContain("Blurred");
    expect(dialog.textContent).toContain("Contains modified Copernicus Sentinel data 2026");
  });

  it("drops the skeleton once the picture is in, which has a text alternative", () => {
    const { dialog } = openView();

    fireEvent.load(
      screen.getByAltText("Sentinel-2 scene of the ground IMG-000042-PAN covered, 20 Nov 2026"),
    );

    expect(dialog.querySelector(".skeleton")).toBeNull();
  });

  it("says so when the picture doesn't load, and keeps its caption", () => {
    const { dialog } = openView();

    fireEvent.error(screen.getByRole("img"));

    expect(screen.getByRole("alert").textContent).toBe(
      "Couldn't load the View. Close it and try again.",
    );
    expect(dialog.textContent).toContain("Contains modified Copernicus Sentinel data 2026");
  });

  it("closes on Escape or Close, and gives the focus back to View", () => {
    const { opener, dialog } = openView();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close" }));

    // The browser turns Escape into a cancel event on the dialog.
    fireEvent(dialog, new Event("cancel", { cancelable: true }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(opener);

    fireEvent.click(opener);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
