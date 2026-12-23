import { type ReactNode, type RefObject, useEffect, useId, useRef } from "react";

import "./ModalDialog.css";

type ModalDialogProps = {
  title: string;
  children: ReactNode;
  /** Esc, or a click outside the panel. Without it neither closes the dialog. */
  onClose?: () => void;
  initialFocus: RefObject<HTMLElement | null>;
  className?: string;
};

/**
 * A modal `<dialog>` on the design brief's dialog surface: focus stays inside it, and returns to
 * the opener on close.
 */
export function ModalDialog({
  title,
  children,
  onClose,
  initialFocus,
  className = "",
}: ModalDialogProps) {
  const titleId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    // The dialog unmounts as it closes, too late for the browser to restore focus by itself.
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    element.showModal();
    initialFocus.current?.focus();
    return () => {
      element.close();
      opener?.focus();
    };
  }, [initialFocus]);
  return (
    <dialog
      ref={dialog}
      className={`modal-dialog ${className}`.trim()}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose?.();
      }}
      onClick={(event) => {
        // A click on the backdrop lands on the dialog itself, outside its panel.
        if (event.target === dialog.current) onClose?.();
      }}
      onKeyDown={(event) => {
        // A browser lets a second Esc close a dialog that refused the first, so it never sees one.
        if (event.key === "Escape" && !onClose) event.preventDefault();
        // Tab goes round the dialog's controls; a modal dialog alone lets it out to the page.
        if (event.key !== "Tab") return;
        const controls = [
          ...(dialog.current?.querySelectorAll<HTMLElement>(
            "input:not(:disabled), button:not(:disabled)",
          ) ?? []),
        ];
        const first = controls[0];
        const last = controls.at(-1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }}
    >
      <div className="modal-panel">
        <h2 id={titleId}>{title}</h2>
        {children}
      </div>
    </dialog>
  );
}
