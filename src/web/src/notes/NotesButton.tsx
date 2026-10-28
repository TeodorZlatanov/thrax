import { useRef, useState } from "react";

import { NotesDrawer } from "./NotesDrawer";

/** The "?" button at the top right of the globe, and the notes drawer it opens. */
export function NotesButton() {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  return (
    <>
      <button
        ref={button}
        type="button"
        className="icon-button notes-button"
        aria-label="Notes on this screen"
        data-tooltip="Notes on this screen"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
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
          <circle cx="12" cy="12" r="10" />
          <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
          <path d="M12 17h.01" />
        </svg>
      </button>
      <NotesDrawer open={open} onClose={() => setOpen(false)} returnFocusTo={button} />
    </>
  );
}
