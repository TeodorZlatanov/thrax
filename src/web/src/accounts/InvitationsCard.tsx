import { useState } from "react";

import { formatUtcDayAndMinute } from "../passes/passTimes";
import { accessText } from "../session/access";
import { cancelInvitation, type Invitation } from "./accountsApi";
import { SkeletonRows } from "./SkeletonRows";

type InvitationsCardProps = {
  /** Null until the first answer. */
  invitations: readonly Invitation[] | null;
  lost: boolean;
  onChanged: () => void;
};

/** The invitations still waiting, without their links, which were shown once. */
export function InvitationsCard({ invitations, lost, onChanged }: InvitationsCardProps) {
  const [cancelling, setCancelling] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const cancel = async (id: string) => {
    setCancelling(id);
    setProblem(null);
    const done = await cancelInvitation(id);
    setCancelling(null);
    if (!done.made) setProblem(done.problem);
    onChanged();
  };

  return (
    <section className="surface card" aria-labelledby="invitations-title">
      <div className="card-head">
        <h3 id="invitations-title">Invitations</h3>
      </div>
      {invitations === null && <SkeletonRows />}
      {invitations?.length === 0 && (
        <p className="muted accounts-empty">No invitations are waiting.</p>
      )}
      {invitations !== null && invitations.length > 0 && (
        <table className={`history-table accounts-table${lost ? " greyed" : ""}`}>
          <thead>
            <tr>
              <th scope="col">Roles</th>
              <th scope="col">Made by</th>
              <th scope="col">Works until</th>
              <th scope="col">
                <span className="visually-hidden">Cancel</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {invitations.map((each) => (
              <tr key={each.id}>
                <td>{accessText(each.access)}</td>
                <td>{each.madeBy ?? "Former user"}</td>
                <td className="time">{formatUtcDayAndMinute(each.expiresAt)} UTC</td>
                <td className="row-actions">
                  <button
                    type="button"
                    className="button small row-action"
                    aria-label={`Cancel the invitation as ${accessText(each.access)}`}
                    disabled={lost || cancelling === each.id}
                    onClick={() => void cancel(each.id)}
                  >
                    Cancel
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {problem && (
        <p className="field-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
