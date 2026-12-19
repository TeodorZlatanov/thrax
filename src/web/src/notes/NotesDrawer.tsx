import { memo, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";

import type { NoteEntry } from "./notes";
import "./NotesDrawer.css";

// The drawer's own heading is an H2, so a note's `##` sections sit under it as H3.
const NOTE_HEADINGS = { h1: "h3", h2: "h3", h3: "h4", h4: "h5" } as const;

/** A note's text, turned from Markdown once: the screen behind the drawer redraws every second. */
const NoteText = memo(function NoteText({ body }: { body: string }) {
  return (
    <Markdown remarkPlugins={[remarkGfm]} components={NOTE_HEADINGS}>
      {body}
    </Markdown>
  );
});

type NotesDrawerProps = {
  /** The notes behind the screen the drawer was opened from, at least one. */
  notes: readonly NoteEntry[];
  open: boolean;
  onClose: () => void;
  /** The control that opened the drawer, which gets focus back when it closes. */
  returnFocusTo: React.RefObject<HTMLElement | null>;
};

/**
 * The notes drawer (S2): a modal dialog from the right edge with the notes behind the screen
 * it was opened from. The native dialog makes the screen behind it inert, keeps focus inside, and closes
 * on Esc; a click on the backdrop closes it too.
 */
export function NotesDrawer({ notes, open, onClose, returnFocusTo }: NotesDrawerProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  // Kept while the page is open, so the drawer reopens on the note last read.
  const [noteId, setNoteId] = useState(notes[0].id);
  const note = notes.find((entry) => entry.id === noteId) ?? notes[0];

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);

  return (
    <dialog
      ref={dialog}
      className="notes-drawer"
      aria-labelledby="notes-drawer-title"
      onClose={() => {
        onClose();
        returnFocusTo.current?.focus();
      }}
      onClick={(event) => {
        // The panel fills the dialog, so only a click on the backdrop lands on the dialog itself.
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
    >
      <div className="notes-panel">
        <header className="notes-head">
          <h2 id="notes-drawer-title">Notes</h2>
          <button
            type="button"
            className="icon-button"
            aria-label="Close notes"
            onClick={() => dialog.current?.close()}
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </header>
        <nav aria-label="Notes on this screen">
          <ul className="notes-list">
            {notes.map((entry) => (
              <li key={entry.id}>
                <button
                  type="button"
                  aria-current={entry.id === note.id ? "true" : undefined}
                  onClick={() => setNoteId(entry.id)}
                >
                  {entry.title}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <p className="notes-notebook mono">Notebook: {note.notebook}</p>
        <article className="note" aria-label={note.title} tabIndex={0}>
          <NoteText body={note.body} />
        </article>
      </div>
    </dialog>
  );
}
