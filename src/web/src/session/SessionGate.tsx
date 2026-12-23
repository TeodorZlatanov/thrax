import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ModalDialog } from "../controls/ModalDialog";
import { addressAfterSignIn, linkTokenOf } from "./afterSignIn";
import type { HeldRole } from "./roles";
import { chooseRole, type SignedInAccount } from "./sessionApi";
import { LinkPage, SignInForm, SignInPage } from "./SignInPage";
import { SessionContext } from "./useSession";
import { useSessionCheck } from "./useSessionCheck";
import { rememberSignedIn, wasSignedIn } from "./wasSignedIn";

/** Start afresh on Mission Overview, with nothing left of whoever was signed in. */
function startAfresh(): void {
  window.location.assign("/");
}

/** Everything an account holds, to tell when any of it changed. */
function heldBy(account: SignedInAccount): string {
  return [...account.roles, account.managesAccounts].join();
}

/**
 * Shows Thrax only to someone signed in, and the sign-in page to anyone else.
 *
 * When the session ends while a screen is open, the screen stays as it is under a dialog that asks
 * to sign in again, so nothing typed is lost. Somebody else signing in there starts afresh.
 */
function SignedInOnly({ children }: { children: ReactNode }) {
  const { latest, unreachable, onlyAccountsDown, take, checkNow } = useSessionCheck();
  // Who the screens were opened for, kept when the session ends.
  const [opened, setOpened] = useState<SignedInAccount | null>(null);
  const [rolesChanged, setRolesChanged] = useState(false);
  const [endedBefore] = useState(wasSignedIn);
  const [elsewhere] = useState(() => addressAfterSignIn(window.location));
  const opensOn = useRef<HTMLInputElement>(null);

  const current = latest?.account ?? null;
  // Followed as its role changes, so it stands right when the session ends.
  if (current !== null && current !== opened && (opened === null || current.id === opened.id)) {
    if (opened !== null && heldBy(opened) !== heldBy(current)) setRolesChanged(true);
    setOpened(current);
  }
  // Another window of this browser signed out, and somebody else in.
  const replaced = opened !== null && current !== null && current.id !== opened.id;

  useEffect(() => {
    if (opened === null) return;
    rememberSignedIn();
    if (elsewhere !== null) window.location.replace(elsewhere);
  }, [opened, elsewhere]);
  useEffect(() => {
    if (replaced) startAfresh();
  }, [replaced]);

  const account = current ?? opened;
  const actAs = useCallback(
    async (role: HeldRole) => {
      try {
        take({ account: await chooseRole(role), firstAccountNeeded: false });
        return true;
      } catch {
        // The role may just have been taken away, which the next check tells.
        checkNow();
        return false;
      }
    },
    [take, checkNow],
  );
  const session = useMemo(
    () => ({ account, onlyAccountsDown, actAs, checkNow }),
    [account, onlyAccountsDown, actAs, checkNow],
  );

  const signedIn = (by: SignedInAccount) => take({ account: by, firstAccountNeeded: false });

  if (opened === null) {
    if (latest === null && !unreachable) return null;
    return (
      <SignInPage
        firstAccountNeeded={latest?.firstAccountNeeded ?? false}
        sessionEnded={endedBefore}
        unreachable={unreachable}
        onSignedIn={signedIn}
        onFirstAccountExists={checkNow}
      />
    );
  }
  if (replaced || elsewhere !== null) return null;

  return (
    <SessionContext value={session}>
      <div className="session-frame">
        {unreachable && (
          <p className="session-strip" role="status">
            Thrax can&apos;t check sessions right now. Retrying.
          </p>
        )}
        {rolesChanged && (
          <p className="session-strip" role="status">
            Your roles changed.
            <button
              type="button"
              className="notice-close"
              aria-label="Close"
              onClick={() => setRolesChanged(false)}
            >
              ×
            </button>
          </p>
        )}
        {children}
        {latest !== null && current === null && (
          // It can't be closed: nothing on the screen under it works without a session.
          <ModalDialog title="Your session ended" initialFocus={opensOn}>
            <p className="muted">Sign in to go on where you were. Nothing you typed is lost.</p>
            <SignInForm
              unreachable={unreachable}
              username={opened.username}
              opensOn={opensOn}
              onSignedIn={signedIn}
            />
          </ModalDialog>
        )}
      </div>
    </SessionContext>
  );
}

/** The way into Thrax: a link's own page, and everything else behind signing in. */
export function SessionGate({ children }: { children: ReactNode }) {
  const [linkToken] = useState(() => linkTokenOf(window.location));
  if (linkToken !== null) return <LinkPage token={linkToken} onSignedIn={startAfresh} />;
  return <SignedInOnly>{children}</SignedInOnly>;
}
