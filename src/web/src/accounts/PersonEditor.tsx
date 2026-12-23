import { useState } from "react";

import { ConfirmDialog } from "../controls/ConfirmDialog";
import { sameAccess } from "../session/access";
import { AccessChoices } from "./AccessChoices";
import {
  type Changed,
  changeAccess,
  deactivate,
  erase,
  makePasswordLink,
  type NewLink,
  type Person,
  reactivate,
} from "./accountsApi";
import { LinkShownOnce } from "./LinkShownOnce";

type PersonEditorProps = {
  person: Person;
  /** The list is out of date and is asked for again. */
  onChanged: () => void;
};

/** What an Account manager changes about somebody else, under their row. */
export function PersonEditor({ person, onChanged }: PersonEditorProps) {
  const [seen, setSeen] = useState(person.access);
  const [was, setWas] = useState(person.access);
  const [access, setAccess] = useState(person.access);
  const [refused, setRefused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [link, setLink] = useState<NewLink | null>(null);
  const [asking, setAsking] = useState<"deactivate" | "erase" | null>(null);
  const edited = !sameAccess(access, was);

  // Somebody else changed it. What is being edited here stays until the service refuses it.
  if (!sameAccess(seen, person.access)) {
    setSeen(person.access);
    if (!edited || refused) {
      setWas(person.access);
      setAccess(person.access);
      setRefused(false);
    }
  }

  /** Make a change, and say why when it can't be made. */
  const run = async <T,>(change: Promise<Changed<T>>): Promise<Changed<T>> => {
    setAsking(null);
    setBusy(true);
    setProblem(null);
    const done = await change;
    setBusy(false);
    if (!done.made) setProblem(done.problem);
    onChanged();
    return done;
  };

  const save = async () => {
    const chosen = access;
    if ((await run(changeAccess(person.id, was, chosen))).made) setWas(chosen);
    else {
      setRefused(true);
      setAccess(was);
    }
  };

  const newLink = async () => {
    const done = await run(makePasswordLink(person.id));
    if (done.made) setLink(done.answer);
  };

  return (
    <div className="person-editor">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (edited && !busy) void save();
        }}
      >
        <AccessChoices access={access} onChange={setAccess} disabled={busy || !person.active} />
        <button type="submit" className="button" disabled={!edited || busy || !person.active}>
          Save
        </button>
        {!person.active && (
          <p className="action-reason">Reactivate the account to change its roles.</p>
        )}
      </form>
      <div className="person-actions">
        <span className="field-label">Account</span>
        <div className="form-buttons">
          {person.active ? (
            <>
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void newLink()}
              >
                New password link
              </button>
              <button
                type="button"
                className="button destructive"
                disabled={busy}
                onClick={() => setAsking("deactivate")}
              >
                Deactivate
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => void run(reactivate(person.id))}
              >
                Reactivate
              </button>
              <button
                type="button"
                className="button destructive"
                disabled={busy}
                onClick={() => setAsking("erase")}
              >
                Erase
              </button>
            </>
          )}
        </div>
        {link && person.active && (
          <>
            <LinkShownOnce key={link.address} link={link} label="Password link" />
            <p className="field-help">The old password works until the link is used.</p>
          </>
        )}
        {problem && (
          <p className="field-problem" role="alert">
            {problem}
          </p>
        )}
      </div>
      {asking === "deactivate" && (
        <ConfirmDialog
          title={`Deactivate ${person.name}?`}
          confirm="Deactivate"
          onConfirm={() => void run(deactivate(person.id))}
          onCancel={() => setAsking(null)}
        >
          They are signed out everywhere at once and can&apos;t sign in. Links they made stop
          working. You can reactivate them.
        </ConfirmDialog>
      )}
      {asking === "erase" && (
        <ConfirmDialog
          title={`Erase ${person.name}?`}
          confirm="Erase"
          typed={person.username}
          onConfirm={() => void run(erase(person.id, person.username))}
          onCancel={() => setAsking(null)}
        >
          Their name, username and password are gone for good, and records say &quot;Former
          user&quot;. This can&apos;t be undone.
        </ConfirmDialog>
      )}
    </div>
  );
}
