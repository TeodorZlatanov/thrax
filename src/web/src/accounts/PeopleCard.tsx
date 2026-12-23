import { Fragment, useState } from "react";

import { formatUtcDayAndMinute } from "../passes/passTimes";
import { accessText } from "../session/access";
import { AccessChoices } from "./AccessChoices";
import type { Person } from "./accountsApi";
import { PersonEditor } from "./PersonEditor";
import { SkeletonRows } from "./SkeletonRows";

type PeopleCardProps = {
  /** Null until the first answer. */
  people: readonly Person[] | null;
  /** Whose screen this is. */
  me: string | null;
  lost: boolean;
  onChanged: () => void;
  onOpenYours: () => void;
};

function OwnRow({ person, onOpenYours }: { person: Person; onOpenYours: () => void }) {
  return (
    <div className="person-editor">
      <div>
        <AccessChoices access={person.access} onChange={() => {}} disabled />
        <p className="action-reason">Another Account manager has to change yours.</p>
      </div>
      <div className="person-actions">
        <span className="field-label">Your name and password</span>
        <div className="form-buttons">
          <button type="button" className="button" onClick={onOpenYours}>
            Your account
          </button>
        </div>
      </div>
    </div>
  );
}

/** Everyone with an account; a row opens to change them. */
export function PeopleCard({ people, me, lost, onChanged, onOpenYours }: PeopleCardProps) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <section className="surface card" aria-labelledby="people-title">
      <div className="card-head">
        <h3 id="people-title">People</h3>
      </div>
      {people === null ? (
        <SkeletonRows />
      ) : (
        <table className={`history-table accounts-table${lost ? " greyed" : ""}`}>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Username</th>
              <th scope="col">Roles</th>
              <th scope="col">Last seen</th>
            </tr>
          </thead>
          <tbody>
            {people.map((person) => {
              const isOpen = open === person.id;
              const toggle = () => setOpen(isOpen ? null : person.id);
              return (
                <Fragment key={person.id}>
                  {/* The name is the row's button for the keyboard; the mouse can use all of it. */}
                  <tr className={isOpen ? "history-row open" : "history-row"} onClick={toggle}>
                    <td>
                      <button type="button" className="row-toggle" aria-expanded={isOpen}>
                        {person.name}
                      </button>
                      {person.id === me && <span className="muted"> (you)</span>}
                    </td>
                    <td>{person.username}</td>
                    <td>
                      {accessText(person.access)}
                      {!person.active && <span className="chip">Deactivated</span>}
                    </td>
                    <td className="time">
                      {person.lastSeenAt === null
                        ? "Over 30 days ago"
                        : `${formatUtcDayAndMinute(person.lastSeenAt)} UTC`}
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="history-expanded">
                      <td colSpan={4}>
                        {person.id === me ? (
                          <OwnRow person={person} onOpenYours={onOpenYours} />
                        ) : (
                          <PersonEditor person={person} onChanged={onChanged} />
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
      {people?.length === 1 && (
        <p className="muted accounts-empty">Invite someone to give them access.</p>
      )}
    </section>
  );
}
