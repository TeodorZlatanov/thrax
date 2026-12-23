import { type Access, parseAccess } from "./access";
import type { HeldRole, Role } from "./roles";

/** The accounts service, which checks the session itself. */
export const ACCOUNTS_URL = "/api/accounts";
/** Who this browser is signed in as. */
export const SESSION_URL = `${ACCOUNTS_URL}/session`;

/** The account a browser is signed in to. */
export type SignedInAccount = {
  id: string;
  name: string;
  username: string;
  /** The roles it holds beside Viewer. */
  roles: HeldRole[];
  actingAs: Role;
  /** Beside any role: whether it may open the Accounts screen. */
  managesAccounts: boolean;
};

/** What a link in someone's hands is for. */
export type LinkFound =
  | { kind: "password"; username: string }
  /** `invitedBy` is null once whoever made it was erased. */
  | { kind: "invitation"; invitedBy: string | null; access: Access };

/** What the page needs before it shows anything. */
export type SessionState = { account: SignedInAccount | null; firstAccountNeeded: boolean };

/** What came of sending one of the sign-in page's forms. */
export type Outcome =
  | { kind: "signed-in"; account: SignedInAccount }
  | { kind: "wrong" }
  | { kind: "wait"; untilMs: number }
  | { kind: "field"; field: string; problem: string }
  | { kind: "first-account-exists" }
  | { kind: "link-ended" }
  | { kind: "unreachable" };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function parseAccount(value: unknown): SignedInAccount {
  if (
    !isRecord(value) ||
    typeof value.id !== "string" ||
    typeof value.name !== "string" ||
    typeof value.username !== "string" ||
    !Array.isArray(value.roles) ||
    !value.roles.every((role) => role === "operator" || role === "instructor") ||
    !(value.acting_as === "viewer" || value.roles.includes(value.acting_as))
  ) {
    throw new Error("Not an account");
  }
  return {
    id: value.id,
    name: value.name,
    username: value.username,
    roles: value.roles,
    actingAs: value.acting_as as Role,
    managesAccounts: value.manages_accounts === true,
  };
}

/** Check `GET /session`'s answer. */
export function parseSession(body: unknown): SessionState {
  if (!isRecord(body)) throw new Error("Not a session");
  return {
    account: body.account === null ? null : parseAccount(body.account),
    firstAccountNeeded: body.first_account_needed === true,
  };
}

async function outcomeOf(response: Response): Promise<Outcome> {
  if (response.ok) {
    return { kind: "signed-in", account: parseAccount((await response.json()).account) };
  }
  if (response.status === 401) return { kind: "wrong" };
  if (response.status === 409) return { kind: "first-account-exists" };
  if (response.status === 410) return { kind: "link-ended" };
  if (response.status === 429) {
    const seconds = Number(response.headers.get("retry-after"));
    return { kind: "wait", untilMs: Date.now() + (seconds > 0 ? seconds : 60) * 1000 };
  }
  if (response.status === 422) {
    const detail: unknown = (await response.json()).detail;
    if (
      isRecord(detail) &&
      typeof detail.field === "string" &&
      typeof detail.problem === "string"
    ) {
      return { kind: "field", field: detail.field, problem: detail.problem };
    }
  }
  return { kind: "unreachable" };
}

async function send(path: string, body: object): Promise<Outcome> {
  try {
    const response = await fetch(`${ACCOUNTS_URL}/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15_000),
    });
    return await outcomeOf(response);
  } catch {
    return { kind: "unreachable" };
  }
}

/** Sign in with a username and its password. */
export function signIn(username: string, password: string): Promise<Outcome> {
  return send("session", { username, password });
}

/** Make the first account, and sign in to it. */
export function createFirstAccount(
  name: string,
  username: string,
  password: string,
): Promise<Outcome> {
  return send("first-account", { name, username, password });
}

/** Give a password link's account a new password, and sign in to it. */
export function choosePassword(token: string, password: string): Promise<Outcome> {
  return send("links/password", { token, password });
}

/** Make the account an invitation is for, and sign in to it. */
export function join(
  token: string,
  name: string,
  username: string,
  password: string,
): Promise<Outcome> {
  return send("links/join", { token, name, username, password });
}

/** What a link is for; null when it no longer works. Throws when nothing answers. */
export async function lookAtLink(token: string): Promise<LinkFound | null> {
  const response = await fetch(`${ACCOUNTS_URL}/links/look`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
    signal: AbortSignal.timeout(5_000),
  });
  if (response.status === 410) return null;
  const body: unknown = response.ok ? await response.json() : null;
  if (isRecord(body) && body.kind === "password" && typeof body.username === "string") {
    return { kind: "password", username: body.username };
  }
  if (isRecord(body) && body.kind === "invitation") {
    const invitedBy = typeof body.invited_by === "string" ? body.invited_by : null;
    return { kind: "invitation", invitedBy, access: parseAccess(body.access) };
  }
  throw new Error(`The link can't be read: ${response.status}`);
}

/** End this browser's session; throws when it can't be ended. */
export async function signOut(): Promise<void> {
  const response = await fetch(SESSION_URL, {
    method: "DELETE",
    signal: AbortSignal.timeout(5_000),
  });
  if (!response.ok) throw new Error(`Signing out answered ${response.status}`);
}

/** Act as another role the account holds, in every window of this browser. */
export async function chooseRole(role: HeldRole): Promise<SignedInAccount> {
  const response = await fetch(`${SESSION_URL}/role`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
    signal: AbortSignal.timeout(5_000),
  });
  if (!response.ok) throw new Error(`Changing the role answered ${response.status}`);
  return parseAccount((await response.json()).account);
}
