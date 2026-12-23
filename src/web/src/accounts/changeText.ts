import { accessText } from "../session/access";
import type { AccountChange, Named } from "./accountsApi";

const ON_THE_COMPUTER = "on the computer running Thrax";

function nameOf(someone: Named | null): string {
  return someone?.name ?? "Former user";
}

/** One account change as a sentence: "Mira changed Ivo's roles to Operator". */
export function changeText({ kind, by, account, access }: AccountChange): string {
  const who = nameOf(by);
  const whom = nameOf(account);
  const as = access === null ? "" : ` as ${accessText(access)}`;
  const to = access === null ? "" : ` to ${accessText(access)}`;
  switch (kind) {
    case "created":
      return `${whom} made the first account`;
    case "invitation-made":
      return `${who} made an invitation to join${as}`;
    case "invitation-cancelled":
      return `${who} cancelled an invitation to join${as}`;
    case "joined":
      return `${whom} joined${as}`;
    case "name-changed":
      return `${whom} changed their name`;
    case "password-link-made":
      return by === null
        ? `A password link for ${whom} was made ${ON_THE_COMPUTER}`
        : `${who} made a password link for ${whom}`;
    case "password-changed":
      return `${whom} changed their password`;
    case "roles-changed":
      return by === null
        ? `${whom}'s roles were changed${to} ${ON_THE_COMPUTER}`
        : `${who} changed ${whom}'s roles${to}`;
    case "deactivated":
      return `${who} deactivated ${whom}`;
    case "reactivated":
      return `${who} reactivated ${whom}`;
    case "erased":
      return `${who} erased an account`;
    case "locked":
      return `${whom} was locked out for up to 15 minutes, after 10 wrong passwords`;
    default:
      return `${kind}: ${whom}`;
  }
}
