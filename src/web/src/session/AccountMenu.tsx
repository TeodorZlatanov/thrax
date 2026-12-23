import { useCallback, useId, useRef, useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { useDismissal } from "../controls/useDismissal";
import { type HeldRole, ROLE_NAMES } from "./roles";
import { signOut } from "./sessionApi";
import { useSession } from "./useSession";
import { forgetSignedIn } from "./wasSignedIn";
import "./AccountMenu.css";

/** Whether a note, a summary or a comment is typed and not sent. */
function somethingUnsent(): boolean {
  return [...document.querySelectorAll("textarea")].some((field) => field.value.trim() !== "");
}

type AccountMenuProps = {
  /** The role was changed here, so the screen can follow it. */
  onActing: (role: HeldRole) => void;
  onOpen: (screen: "your-account" | "accounts") => void;
};

/** The foot of the rail: who is signed in and as what, and a menu above it to change either. */
export function AccountMenu({ onActing, onOpen }: AccountMenuProps) {
  const { account, actAs } = useSession();
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const [failed, setFailed] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useDismissal(open && !asking, close, root, button);
  if (account === null) return null;

  const change = async (role: HeldRole) => {
    setFailed(false);
    if (!(await actAs(role))) {
      setFailed(true);
      return;
    }
    setOpen(false);
    onActing(role);
  };

  const openScreen = (screen: "your-account" | "accounts") => {
    setOpen(false);
    onOpen(screen);
  };

  const leave = async () => {
    setAsking(false);
    setFailed(false);
    try {
      await signOut();
    } catch {
      setFailed(true);
      return;
    }
    forgetSignedIn();
    window.location.assign("/");
  };

  return (
    <div className="rail-account" ref={root}>
      <button
        ref={button}
        type="button"
        className={open ? "rail-item active" : "rail-item"}
        aria-label={`Your account: ${account.name}`}
        aria-expanded={open}
        aria-controls={menuId}
        onClick={() => {
          setFailed(false);
          setOpen((was) => !was);
        }}
      >
        {/* Lucide circle-user-round. */}
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M18 20a6 6 0 0 0-12 0" />
          <circle cx="12" cy="10" r="4" />
          <circle cx="12" cy="12" r="10" />
        </svg>
        <span className="rail-label">{account.name}</span>
      </button>
      {open && (
        <div id={menuId} className="account-menu" role="group" aria-label="Your account">
          <p>
            {account.name}
            <small>
              {account.username} · {ROLE_NAMES[account.actingAs]}
            </small>
          </p>
          <hr />
          {account.roles.length > 1 &&
            account.roles
              .filter((role) => role !== account.actingAs)
              .map((role) => (
                <button key={role} type="button" onClick={() => void change(role)}>
                  Act as {ROLE_NAMES[role]}
                </button>
              ))}
          <button type="button" onClick={() => openScreen("your-account")}>
            Your account
          </button>
          {account.managesAccounts && (
            <button type="button" onClick={() => openScreen("accounts")}>
              Accounts
            </button>
          )}
          <button
            type="button"
            onClick={() => (somethingUnsent() ? setAsking(true) : void leave())}
          >
            Sign out
          </button>
          {failed && (
            <p className="account-menu-problem" role="alert">
              Couldn&apos;t reach Thrax&apos;s accounts. Try again.
            </p>
          )}
        </div>
      )}
      {asking && (
        <ConfirmDialog
          title="Sign out?"
          confirm="Sign out"
          onConfirm={() => void leave()}
          onCancel={() => setAsking(false)}
        >
          What you typed and haven&apos;t sent is lost.
        </ConfirmDialog>
      )}
    </div>
  );
}
