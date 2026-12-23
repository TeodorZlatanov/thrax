import { type FormEvent, useRef, useState } from "react";

import { formatUtcDayAndMinute } from "../passes/passTimes";
import { isLost, usePoll } from "../polling/usePoll";
import { AccountField } from "../session/AccountField";
import { type Field, FIELDS } from "../session/accountFields";
import { ROLE_NAMES } from "../session/roles";
import type { SignedInAccount } from "../session/sessionApi";
import { useSession } from "../session/useSession";
import { useTimeLeft } from "../session/useTimeLeft";
import {
  type Changed,
  changeName,
  changePassword,
  endOtherSessions,
  endSession,
  OWN_SESSIONS_URL,
  parseOwnSessions,
  UNREACHABLE,
} from "./accountsApi";
import { SkeletonRows } from "./SkeletonRows";
import "./Accounts.css";

const SESSIONS_POLL_MS = 10_000;
const NEW_PASSWORD: Field = { ...FIELDS.newPassword, label: "New password" };

/** Everything the account holds: "Operator, Instructor", or "Viewer". */
function holds(account: SignedInAccount): string {
  const held = account.roles.map((role) => ROLE_NAMES[role]);
  if (account.managesAccounts) held.push("Account manager");
  return held.join(", ") || "Viewer";
}

function NameCard({ account }: { account: SignedInAccount }) {
  const { checkNow } = useSession();
  const [name, setName] = useState(account.name);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    if (name.trim() === "") {
      setProblem(FIELDS.name.missing);
      return;
    }
    setSaving(true);
    setProblem(null);
    const done = await changeName(name);
    setSaving(false);
    if (done.made) {
      setName(name.trim());
      setSaved(true);
      checkNow();
      return;
    }
    if (done.problem === UNREACHABLE) setName(account.name);
    setProblem(done.problem);
  };

  return (
    <section className="surface card" aria-labelledby="you-title">
      <div className="card-head">
        <h3 id="you-title">You</h3>
      </div>
      <form className="account-form" noValidate onSubmit={(event) => void save(event)}>
        <AccountField
          field={FIELDS.name}
          value={name}
          onChange={(typed) => {
            setName(typed);
            setSaved(false);
            setProblem(null);
          }}
          problem={problem}
        />
        <button type="submit" className="button" disabled={saving || name.trim() === account.name}>
          Save name
        </button>
        <p className="action-reason" role="status">
          {saved && "Name changed."}
        </p>
      </form>
      <dl className="account-facts">
        <div>
          <dt>Username</dt>
          <dd>{account.username}</dd>
        </div>
        <div>
          <dt>Roles</dt>
          <dd>{holds(account)}</dd>
        </div>
      </dl>
    </section>
  );
}

function PasswordCard({ username, onChanged }: { username: string; onChanged: () => void }) {
  const current = useRef<HTMLInputElement>(null);
  const next = useRef<HTMLInputElement>(null);
  const [typed, setTyped] = useState({ current: "", password: "" });
  const [problem, setProblem] = useState<{ field: string; text: string } | null>(null);
  const [sending, setSending] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [waiting, waitUntil] = useTimeLeft();

  const refuse = (field: string, text: string) => {
    setProblem({ field, text });
    (field === "current" ? current : next).current?.focus();
  };

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (sending || waiting !== null) return;
    if (typed.current === "") return refuse("current", FIELDS.currentPassword.missing);
    if (typed.password === "") return refuse("password", "Choose a new password.");
    setProblem(null);
    setSaid(null);
    setSending(true);
    const outcome = await changePassword(typed.current, typed.password);
    setSending(false);
    switch (outcome.kind) {
      case "changed":
        setTyped({ current: "", password: "" });
        setSaid("Password changed. You were signed out everywhere else.");
        onChanged();
        break;
      case "field":
        refuse(outcome.field, outcome.problem);
        break;
      case "wait":
        waitUntil(outcome.untilMs);
        break;
      case "unreachable":
        setSaid(UNREACHABLE);
        break;
    }
  };

  const change = (field: "current" | "password") => (value: string) => {
    setTyped((was) => ({ ...was, [field]: value }));
    setSaid(null);
    if (problem?.field === field) setProblem(null);
  };
  const problemOf = (field: string) => (problem?.field === field ? problem.text : null);

  return (
    <section className="surface card" aria-labelledby="password-title">
      <div className="card-head">
        <h3 id="password-title">Password</h3>
      </div>
      <form className="account-form" noValidate onSubmit={(event) => void send(event)}>
        {/* Tells a password manager whose password this is. */}
        <input type="text" autoComplete="username" value={username} readOnly hidden />
        <AccountField
          field={FIELDS.currentPassword}
          value={typed.current}
          onChange={change("current")}
          problem={problemOf("current")}
          input={current}
        />
        <AccountField
          field={NEW_PASSWORD}
          value={typed.password}
          onChange={change("password")}
          problem={problemOf("password")}
          input={next}
        />
        <button type="submit" className="button" disabled={sending || waiting !== null}>
          Change password
        </button>
        {/* The countdown changes each second, which a screen reader shouldn't read out. */}
        <p className="action-reason" role={waiting === null ? "status" : undefined}>
          {waiting === null ? (
            said
          ) : (
            <>
              Too many tries. Try again in <span className="mono">{waiting}</span>.
            </>
          )}
        </p>
      </form>
    </section>
  );
}

function SessionsCard({ changes, onChanged }: { changes: number; onChanged: () => void }) {
  const poll = usePoll(OWN_SESSIONS_URL, SESSIONS_POLL_MS, parseOwnSessions, {
    refreshKey: String(changes),
  });
  const lost = isLost(poll);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const alone = (poll.latest?.length ?? 0) <= 1;

  const end = async (ending: Promise<Changed>) => {
    setBusy(true);
    setProblem(null);
    const done = await ending;
    setBusy(false);
    if (!done.made) setProblem(done.problem);
    onChanged();
  };

  return (
    <section className="surface card" aria-labelledby="signed-in-title">
      <div className="card-head">
        <h3 id="signed-in-title">Where you are signed in</h3>
        {!alone && (
          <button
            type="button"
            className="button small"
            disabled={busy || lost}
            onClick={() => void end(endOtherSessions())}
          >
            Sign out everywhere else
          </button>
        )}
      </div>
      {poll.latest === null ? (
        <SkeletonRows />
      ) : (
        <table className={`history-table accounts-table${lost ? " greyed" : ""}`}>
          <thead>
            <tr>
              <th scope="col">Browser</th>
              <th scope="col">Since</th>
              <th scope="col">Last used</th>
              <th scope="col">
                <span className="visually-hidden">Sign out</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {poll.latest.map((each) => (
              <tr key={each.id}>
                <td>{each.browser}</td>
                <td className="time">{formatUtcDayAndMinute(each.startedAt)} UTC</td>
                <td className="time">{formatUtcDayAndMinute(each.lastUsedAt)} UTC</td>
                <td className="row-actions">
                  {each.thisBrowser ? (
                    <span className="muted">This browser</span>
                  ) : (
                    <button
                      type="button"
                      className="button small row-action"
                      aria-label={`Sign out ${each.browser}`}
                      disabled={busy || lost}
                      onClick={() => void end(endSession(each.id))}
                    >
                      Sign out
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {poll.latest !== null && alone && (
        <p className="muted accounts-empty">You aren&apos;t signed in anywhere else.</p>
      )}
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}

/** The Your account screen (S22): one's own name, password and sessions, for everyone. */
export function YourAccount() {
  const { account } = useSession();
  const [changes, setChanges] = useState(0);
  const changed = () => setChanges((count) => count + 1);
  if (account === null) return null;
  return (
    <section className="screen accounts" aria-labelledby="your-account-title">
      <header className="screen-head">
        <div>
          <h1 id="your-account-title">Your account</h1>
          <p className="screen-line">Your name, your password, and where you are signed in</p>
        </div>
      </header>
      <div className="your-account-cards">
        <NameCard account={account} />
        <PasswordCard username={account.username} onChanged={changed} />
      </div>
      <SessionsCard changes={changes} onChanged={changed} />
    </section>
  );
}
