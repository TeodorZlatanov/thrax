import { type ReactNode, useEffect, useId, useRef, useState } from "react";

import "./ConfirmDialog.css";

type ConfirmDialogProps = {
  title: string;
  /** What follows, and whether it can be undone. */
  children: ReactNode;
  /** The destructive button, named for what it does: "Send TX OFF". */
  confirm: string;
  onConfirm: () => void;
  onCancel: () => void;
  /** What the Operator must type before confirming, for what can't be undone or got back. */
  typed?: string;
};

/**
 * The design brief's confirmation for a risky Command. It is a modal `<dialog>`, so focus stays
 * inside and returns to the opener on close; focus starts on Cancel, so Enter alone can't confirm.
 * Esc and a click outside cancel.
 */
export function ConfirmDialog({
  title,
  children,
  confirm,
  onConfirm,
  onCancel,
  typed,
}: ConfirmDialogProps) {
  const typedId = useId();
  const [typing, setTyping] = useState("");
  const typedInput = useRef<HTMLInputElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    // The dialog unmounts as it closes, too late for the browser to restore focus by itself.
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    element.showModal();
    cancel.current?.focus();
    return () => {
      element.close();
      opener?.focus();
    };
  }, []);
  return (
    <dialog
      ref={dialog}
      className="confirm-dialog"
      aria-labelledby="confirm-dialog-title"
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog itself, outside its panel.
        if (event.target === dialog.current) onCancel();
      }}
      onKeyDown={(event) => {
        // Tab goes round the field and the buttons; a modal dialog alone lets it out to the page.
        if (event.key !== "Tab") return;
        const first = typedInput.current ?? cancel.current;
        const last = confirmButton.current?.disabled ? cancel.current : confirmButton.current;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }}
    >
      <div className="confirm-panel">
        <h2 id="confirm-dialog-title">{title}</h2>
        <div className="confirm-body">{children}</div>
        {typed !== undefined && (
          <div className="confirm-typed">
            <label htmlFor={typedId}>
              Type <span className="mono">{typed}</span> to confirm
            </label>
            <input
              ref={typedInput}
              id={typedId}
              className="field-input mono"
              autoComplete="off"
              spellCheck={false}
              value={typing}
              onChange={(event) => setTyping(event.target.value)}
            />
          </div>
        )}
        <div className="confirm-actions">
          <button ref={cancel} type="button" className="button" onClick={onCancel}>
            Cancel
          </button>
          <button
            ref={confirmButton}
            type="button"
            className="button destructive"
            disabled={typed !== undefined && typing.trim() !== typed}
            onClick={onConfirm}
          >
            {confirm}
          </button>
        </div>
      </div>
    </dialog>
  );
}
