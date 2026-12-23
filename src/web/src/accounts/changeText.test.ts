import { expect, it } from "vitest";

import type { AccountChange } from "./accountsApi";
import { changeText } from "./changeText";

const MIRA = { name: "Mira" };
const IVO = { name: "Ivo" };
const OPERATOR = { isOperator: true, isInstructor: false, managesAccounts: false };
const VIEWER = { isOperator: false, isInstructor: false, managesAccounts: false };

function change(kind: string, rest: Partial<AccountChange> = {}): AccountChange {
  return { id: 1, at: "2026-12-23T09:00:00Z", kind, by: MIRA, account: IVO, access: null, ...rest };
}

it.each([
  [
    change("invitation-made", { account: null, access: OPERATOR }),
    "Mira made an invitation to join as Operator",
  ],
  [change("joined", { by: IVO, access: VIEWER }), "Ivo joined as Viewer"],
  [change("roles-changed", { access: OPERATOR }), "Mira changed Ivo's roles to Operator"],
  // From before the change kept what it gave.
  [change("roles-changed"), "Mira changed Ivo's roles"],
  [
    change("password-link-made", { by: null }),
    "A password link for Ivo was made on the computer running Thrax",
  ],
  [change("deactivated", { account: { name: null } }), "Mira deactivated Former user"],
  [
    change("locked", { by: null }),
    "Ivo was locked out for up to 15 minutes, after 10 wrong passwords",
  ],
])("says who did what to whom", (given, text) => {
  expect(changeText(given)).toBe(text);
});
