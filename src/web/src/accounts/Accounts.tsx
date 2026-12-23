import { useCallback, useState } from "react";

import { isLost, usePoll } from "../polling/usePoll";
import { useSession } from "../session/useSession";
import {
  CHANGES_URL,
  INVITATIONS_URL,
  parseChanges,
  parseInvitations,
  parsePeople,
  PEOPLE_URL,
} from "./accountsApi";
import { ChangesCard } from "./ChangesCard";
import { InvitationsCard } from "./InvitationsCard";
import { InviteDialog } from "./InviteDialog";
import { PeopleCard } from "./PeopleCard";
import "./Accounts.css";

// Only another Account manager changes them meanwhile; one's own change asks again at once.
const POLL_MS = 10_000;

type AccountsProps = {
  /** Open Mission Overview, for someone this screen isn't for. */
  onLeave: () => void;
  /** Open Your account. */
  onOpenYours: () => void;
};

function ManagersOnly({ onLeave }: { onLeave: () => void }) {
  return (
    <section className="screen" aria-labelledby="accounts-title">
      <header className="screen-head">
        <div>
          <h1 id="accounts-title">Accounts</h1>
          <p className="screen-line">This screen is for Account managers.</p>
        </div>
      </header>
      <button type="button" className="button" onClick={onLeave}>
        Open Mission Overview
      </button>
    </section>
  );
}

function ManagedAccounts({ onOpenYours }: { onOpenYours: () => void }) {
  const { account } = useSession();
  const [changes, setChanges] = useState(0);
  const [inviting, setInviting] = useState(false);
  const refresh = { refreshKey: String(changes) };
  const people = usePoll(PEOPLE_URL, POLL_MS, parsePeople, refresh);
  const invitations = usePoll(INVITATIONS_URL, POLL_MS, parseInvitations, refresh);
  const accountChanges = usePoll(CHANGES_URL, POLL_MS, parseChanges, refresh);
  const changed = useCallback(() => setChanges((count) => count + 1), []);

  return (
    <section className="screen accounts" aria-labelledby="accounts-title">
      <header className="screen-head">
        <div>
          <h1 id="accounts-title">Accounts</h1>
          <p className="screen-line">Who may use Thrax, and what each of them may do</p>
        </div>
        <div className="actions">
          <button
            type="button"
            className="button primary"
            aria-haspopup="dialog"
            disabled={isLost(people)}
            onClick={() => setInviting(true)}
          >
            Invite
          </button>
        </div>
      </header>
      <PeopleCard
        people={people.latest}
        me={account?.id ?? null}
        lost={isLost(people)}
        onChanged={changed}
        onOpenYours={onOpenYours}
      />
      <InvitationsCard
        invitations={invitations.latest}
        lost={isLost(invitations)}
        onChanged={changed}
      />
      <ChangesCard newest={accountChanges.latest} lost={isLost(accountChanges)} />
      {inviting && <InviteDialog onInvited={changed} onClose={() => setInviting(false)} />}
    </section>
  );
}

/** The Accounts screen (S21): who may use Thrax, for Account managers. */
export function Accounts({ onLeave, onOpenYours }: AccountsProps) {
  const { account } = useSession();
  if (!account?.managesAccounts) return <ManagersOnly onLeave={onLeave} />;
  return <ManagedAccounts onOpenYours={onOpenYours} />;
}
