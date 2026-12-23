import { type ReactNode, type RefObject, useEffect, useState } from "react";

import { screenForPath } from "../shell/screens";
import { ThraxMark } from "../shell/ThraxMark";
import { accessText } from "./access";
import { AccountForm } from "./AccountForm";
import { FIELDS } from "./accountFields";
import { OrbitsGlobe } from "./OrbitsGlobe";
import {
  choosePassword,
  createFirstAccount,
  join,
  type LinkFound,
  lookAtLink,
  signIn,
  type SignedInAccount,
} from "./sessionApi";
import "../commanding/Commanding.css";
import "./SignInPage.css";

const ASK_AGAIN_AFTER_MS = 2_000;
const FORGOTTEN = "Forgot your password? Ask whoever manages accounts for a new link.";

/** The sign-in form, on the page and in the dialog over a screen whose session ended. */
export function SignInForm({
  unreachable,
  username,
  opensOn,
  onSignedIn,
}: {
  unreachable: boolean;
  username?: string;
  opensOn?: RefObject<HTMLInputElement | null>;
  onSignedIn: (account: SignedInAccount) => void;
}) {
  return (
    <AccountForm
      fields={[FIELDS.username, FIELDS.password]}
      action="Sign in"
      submit={(typed) => signIn(typed.username, typed.password)}
      onSignedIn={onSignedIn}
      unreachable={unreachable}
      username={username}
      opensOn={opensOn}
      hint={FORGOTTEN}
    />
  );
}

/** The page around each of its forms: the Thrax mark, and a globe with spacecraft in orbit. */
function Page({ children }: { children: ReactNode }) {
  return (
    <div className="sign-in-page">
      <main>
        <div className="sign-in-brand">
          <ThraxMark />
          THRAX
        </div>
        <div className="sign-in-form">{children}</div>
        <p className="muted">Simulated spacecraft on real orbits. Nothing is transmitted.</p>
      </main>
      <OrbitsGlobe />
    </div>
  );
}

function EndedLink() {
  return (
    <>
      <h1>This link no longer works</h1>
      <p className="muted">
        It was used or cancelled, or it is more than 7 days old. Ask whoever manages accounts for a
        new one.
      </p>
      <button type="button" className="button primary" onClick={() => window.location.assign("/")}>
        Go to sign in
      </button>
    </>
  );
}

/** What the holder of an open link does with it: join, or choose a new password. */
function LinkForm({
  token,
  found,
  unreachable,
  onSignedIn,
  onEnded,
}: {
  token: string;
  /** Null until the link was looked at. */
  found: LinkFound | null;
  unreachable: boolean;
  onSignedIn: () => void;
  onEnded: () => void;
}) {
  const shared = { onSignedIn, onEnded, unreachable };
  if (found === null) {
    return (
      <p className="muted" role="status">
        {unreachable ? "Thrax can't check accounts right now. Retrying." : "Checking your link."}
      </p>
    );
  }
  if (found.kind === "invitation") {
    const as = accessText(found.access);
    return (
      <>
        <h1>Join Thrax</h1>
        <p className="muted">
          {found.invitedBy === null
            ? `You're invited as ${as}.`
            : `${found.invitedBy} invited you as ${as}.`}
        </p>
        <AccountForm
          fields={[FIELDS.name, FIELDS.username, FIELDS.newPassword]}
          action="Create account"
          submit={(typed) => join(token, typed.name, typed.username, typed.password)}
          {...shared}
        />
      </>
    );
  }
  return (
    <>
      <h1>Choose a new password</h1>
      <p className="muted">For {found.username}. Every other browser is signed out.</p>
      <AccountForm
        fields={[FIELDS.newPassword]}
        action="Save password"
        submit={(typed) => choosePassword(token, typed.password)}
        {...shared}
      />
    </>
  );
}

/** The page an invitation or a password link opens. */
export function LinkPage({ token, onSignedIn }: { token: string; onSignedIn: () => void }) {
  const [found, setFound] = useState<LinkFound | null>(null);
  const [ended, setEnded] = useState(false);
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    let gone = false;
    let again: ReturnType<typeof setTimeout> | undefined;
    const look = async () => {
      try {
        const answer = await lookAtLink(token);
        if (gone) return;
        setUnreachable(false);
        if (answer) setFound(answer);
        else setEnded(true);
      } catch {
        if (gone) return;
        setUnreachable(true);
        again = setTimeout(() => void look(), ASK_AGAIN_AFTER_MS);
      }
    };
    void look();
    return () => {
      gone = true;
      clearTimeout(again);
    };
  }, [token]);

  return (
    <Page>
      {ended ? (
        <EndedLink />
      ) : (
        <LinkForm
          token={token}
          found={found}
          unreachable={unreachable}
          onSignedIn={onSignedIn}
          onEnded={() => setEnded(true)}
        />
      )}
    </Page>
  );
}

type SignInPageProps = {
  /** Nobody has an account yet, so the page makes the first one. */
  firstAccountNeeded: boolean;
  /** This browser's session ended before Thrax was opened. */
  sessionEnded: boolean;
  unreachable: boolean;
  onSignedIn: (account: SignedInAccount) => void;
  /** Somebody else made the first account meanwhile. */
  onFirstAccountExists: () => void;
};

/** The screen's name as its address gives it: "Commanding". */
function screenAsked(): string | null {
  const screen = screenForPath(window.location.pathname);
  if (screen === "mission-overview") return null;
  return screen
    .split("-")
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

/** The sign-in page (S20), for anyone signed out. It shows nothing about the mission. */
export function SignInPage({
  firstAccountNeeded,
  sessionEnded,
  unreachable,
  onSignedIn,
  onFirstAccountExists,
}: SignInPageProps) {
  const [tooLate, setTooLate] = useState(false);
  if (firstAccountNeeded && !tooLate) {
    return (
      <Page>
        <h1>Create the first account</h1>
        <p className="muted">
          Nobody has an account yet. This one can use every screen and manage the others.
        </p>
        <AccountForm
          fields={[FIELDS.name, FIELDS.username, FIELDS.newPassword]}
          action="Create account"
          submit={(typed) => createFirstAccount(typed.name, typed.username, typed.password)}
          onSignedIn={onSignedIn}
          onEnded={() => {
            setTooLate(true);
            onFirstAccountExists();
          }}
          unreachable={unreachable}
        />
      </Page>
    );
  }
  const screen = screenAsked();
  return (
    <Page>
      <h1>Sign in</h1>
      {tooLate && (
        <p className="surface sign-in-note">
          The first account exists now. Sign in, or ask for an invitation.
        </p>
      )}
      {sessionEnded && !tooLate && (
        <p className="surface sign-in-note">
          Your session ended.{screen && ` Sign in to go back to ${screen}.`}
        </p>
      )}
      <SignInForm unreachable={unreachable} onSignedIn={onSignedIn} />
    </Page>
  );
}
