import type { ReactNode } from "react";

import { type HeldRole, ROLE_NAMES, useActsAs } from "./roles";
import { useSession } from "./useSession";
import "./OnlyFor.css";

/**
 * Controls only one role may use. For anyone else they stay on the screen, disabled, with what was
 * typed into them; the screen's `RoleReason` says why.
 */
export function OnlyFor({ role, children }: { role: HeldRole; children: ReactNode }) {
  const actsAs = useActsAs(role);
  // A disabled fieldset disables every control in it, and nothing remounts when the role changes.
  return (
    <fieldset className="only-for" role="none" disabled={!actsAs}>
      {children}
    </fieldset>
  );
}

/** Why the actions here can't be used, and the way to them for someone who holds the role. */
export function RoleReason({ role }: { role: HeldRole }) {
  const { account, actAs } = useSession();
  if (account === null || account.actingAs === role) return null;
  if (!account.roles.includes(role)) {
    return <p className="role-reason">Only an {ROLE_NAMES[role]} can do this.</p>;
  }
  return (
    <p className="role-reason">
      Needs {ROLE_NAMES[role]}. You&apos;re acting as {ROLE_NAMES[account.actingAs]}.
      <button type="button" className="button small" onClick={() => void actAs(role)}>
        Switch
      </button>
    </p>
  );
}
