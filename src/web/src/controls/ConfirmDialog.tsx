import { type ReactNode, useId, useRef, useState } from "react";

import { ModalDialog } from "./ModalDialog";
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
 * The design brief's confirmation for a risky Command. Focus starts on Cancel, so Enter alone
 * can't confirm. Esc and a click outside cancel.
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
  const cancel = useRef<HTMLButtonElement>(null);
  return (
    <ModalDialog title={title} onClose={onCancel} initialFocus={cancel}>
      <div className="confirm-body">{children}</div>
      {typed !== undefined && (
        <div className="confirm-typed">
          <label htmlFor={typedId}>
            Type <span className="mono">{typed}</span> to confirm
          </label>
          <input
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
          type="button"
          className="button destructive"
          disabled={typed !== undefined && typing.trim() !== typed}
          onClick={onConfirm}
        >
          {confirm}
        </button>
      </div>
    </ModalDialog>
  );
}
