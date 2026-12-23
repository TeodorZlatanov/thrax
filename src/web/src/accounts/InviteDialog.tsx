import { useRef, useState } from "react";

import { ModalDialog } from "../controls/ModalDialog";
import type { Access } from "../session/access";
import { AccessChoices } from "./AccessChoices";
import { invite, type NewLink } from "./accountsApi";
import { LinkShownOnce } from "./LinkShownOnce";

type InviteDialogProps = {
  /** An invitation was made, so the list has one more. */
  onInvited: () => void;
  onClose: () => void;
};

/** Invite: choose the roles, make the link, and copy it. Thrax sends nothing itself. */
export function InviteDialog({ onInvited, onClose }: InviteDialogProps) {
  const cancel = useRef<HTMLButtonElement>(null);
  const [access, setAccess] = useState<Access>({
    isOperator: false,
    isInstructor: false,
    managesAccounts: false,
  });
  const [link, setLink] = useState<NewLink | null>(null);
  const [making, setMaking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const make = async () => {
    setMaking(true);
    setProblem(null);
    const made = await invite(access);
    setMaking(false);
    if (made.made) {
      setLink(made.answer);
      onInvited();
    } else setProblem(made.problem);
  };

  return (
    // A stray click outside mustn't lose a link that is shown only once.
    <ModalDialog
      title="Invite someone"
      onClose={link === null ? onClose : undefined}
      initialFocus={cancel}
    >
      {link === null ? (
        <>
          <AccessChoices access={access} onChange={setAccess} disabled={making} />
          {problem && (
            <p className="field-problem" role="alert">
              {problem}
            </p>
          )}
        </>
      ) : (
        <>
          <p className="muted">
            Send this link yourself. Whoever opens it makes their own account.
          </p>
          <LinkShownOnce link={link} label="Invitation link" />
        </>
      )}
      <div className="confirm-actions">
        <button ref={cancel} type="button" className="button" onClick={onClose}>
          {link === null ? "Cancel" : "Done"}
        </button>
        {link === null && (
          <button
            type="button"
            className="button primary"
            disabled={making}
            onClick={() => void make()}
          >
            Make link
          </button>
        )}
      </div>
    </ModalDialog>
  );
}
