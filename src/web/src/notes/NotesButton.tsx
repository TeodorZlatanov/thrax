import { useMemo, useRef, useState } from "react";

import type { Screen } from "../shell/screens";
import { bundledNotes } from "./notes";
import { NotesDrawer } from "./NotesDrawer";

/** The "?" button on a screen, and the notes drawer it opens; nothing when the screen has no notes. */
export function NotesButton({ screen, className }: { screen: Screen; className: string }) {
  const notes = useMemo(() => bundledNotes(screen), [screen]);
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  if (notes.length === 0) return null;
  return (
    <>
      <button
        ref={button}
        type="button"
        className={`icon-button ${className}`}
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
      <NotesDrawer
        notes={notes}
        open={open}
        onClose={() => setOpen(false)}
        returnFocusTo={button}
      />
    </>
  );
}
