import { type Access, accessBody, parseAccess } from "../session/access";
import { askThrax } from "../session/askThrax";
import { ACCOUNTS_URL } from "../session/sessionApi";

export const PEOPLE_URL = `${ACCOUNTS_URL}/people`;
export const INVITATIONS_URL = `${ACCOUNTS_URL}/invitations`;
export const CHANGES_URL = `${ACCOUNTS_URL}/changes`;
export const OWN_SESSIONS_URL = `${ACCOUNTS_URL}/me/sessions`;

/** How many account changes the service answers with at once; fewer are the last ones. */
export const CHANGES_AT_ONCE = 50;

export const UNREACHABLE = "Couldn't reach Thrax's accounts. Try again.";

/** Someone with an account, as an Account manager sees them. */
export type Person = {
  id: string;
  name: string;
  username: string;
  access: Access;
  active: boolean;
  /** Null when it was over 30 days ago. */
  lastSeenAt: string | null;
};

/** An invitation still waiting to be used. */
export type Invitation = {
  id: string;
  access: Access;
  /** Null once whoever made it was erased. */
  madeBy: string | null;
  expiresAt: string;
};

/** Who an account change is by or about; the name is null once they were erased. */
export type Named = { name: string | null };

/** One change to an account or a link. */
export type AccountChange = {
  id: number;
  at: string;
  kind: string;
  /** Null when nobody signed in did it. */
  by: Named | null;
  /** Null for an invitation, which has no account yet. */
  account: Named | null;
  /** What they hold from then on, where the change is about that. */
  access: Access | null;
};

/** One place this account is signed in. */
export type OpenSession = {
  id: string;
  browser: string;
  startedAt: string;
  lastUsedAt: string;
  thisBrowser: boolean;
};

/** A link just made. Its address is known only now. */
export type NewLink = { address: string; expiresAt: string };

/** Whether a change was made, or why not. */
export type Changed<T = null> = { made: true; answer: T } | { made: false; problem: string };

/** What came of changing one's own password. */
export type PasswordOutcome =
  | { kind: "changed" }
  | { kind: "field"; field: string; problem: string }
  | { kind: "wait"; untilMs: number }
  | { kind: "unreachable" };

type Json = Record<string, unknown>;

function record(value: unknown): Json {
  if (typeof value !== "object" || value === null) throw new Error("Not an object");
  return value as Json;
}

function text(value: unknown): string {
  if (typeof value !== "string") throw new Error("Not a text");
  return value;
}

function textOrNull(value: unknown): string | null {
  return value === null ? null : text(value);
}

function flag(value: unknown): boolean {
  if (typeof value !== "boolean") throw new Error("Not a yes or no");
  return value;
}

function listOf<T>(parse: (each: Json) => T): (body: unknown) => T[] {
  return (body) => {
    if (!Array.isArray(body)) throw new Error("Not a list");
    return body.map((each) => parse(record(each)));
  };
}

function named(value: unknown): Named | null {
  return value === null ? null : { name: textOrNull(record(value).name) };
}

export const parsePeople = listOf<Person>((each) => ({
  id: text(each.id),
  name: text(each.name),
  username: text(each.username),
  access: parseAccess(each.access),
  active: flag(each.active),
  lastSeenAt: textOrNull(each.last_seen_at),
}));

export const parseInvitations = listOf<Invitation>((each) => ({
  id: text(each.id),
  access: parseAccess(each.access),
  madeBy: textOrNull(each.made_by),
  expiresAt: text(each.expires_at),
}));

export const parseChanges = listOf<AccountChange>((each) => ({
  id: Number(each.id),
  at: text(each.at),
  kind: text(each.kind),
  by: named(each.by),
  account: named(each.account),
  access: each.access === null ? null : parseAccess(each.access),
}));

export const parseOwnSessions = listOf<OpenSession>((each) => ({
  id: text(each.id),
  browser: text(each.browser),
  startedAt: text(each.started_at),
  lastUsedAt: text(each.last_used_at),
  thisBrowser: flag(each.this_browser),
}));

function ask(method: string, url: string, body?: object): Promise<Response> {
  return askThrax(url, {
    method,
    headers: body && { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(10_000),
  });
}

/** Ask for a change; a refusal comes back with the service's own reason. */
async function change<T>(
  method: string,
  url: string,
  body: object | undefined,
  read: (response: Response) => Promise<T>,
): Promise<Changed<T>> {
  try {
    const response = await ask(method, url, body);
    if (response.ok) return { made: true, answer: await read(response) };
    const { detail } = record(await response.json());
    if (typeof detail === "string") return { made: false, problem: detail };
    if (response.status === 422) return { made: false, problem: text(record(detail).problem) };
  } catch {
    // Nothing answered, or not in a way that can be read.
  }
  return { made: false, problem: UNREACHABLE };
}

const nothing = async () => null;

async function newLink(response: Response): Promise<NewLink> {
  const made = record(await response.json());
  return {
    address: `${window.location.origin}/link#${text(made.token)}`,
    expiresAt: text(made.expires_at),
  };
}

/** Make an invitation to an account with `access`. */
export function invite(access: Access): Promise<Changed<NewLink>> {
  return change("POST", INVITATIONS_URL, accessBody(access), newLink);
}

/** Stop an invitation's link from working. */
export function cancelInvitation(id: string): Promise<Changed> {
  return change("DELETE", `${INVITATIONS_URL}/${id}`, undefined, nothing);
}

/** Give someone exactly `becomes`; refused if they no longer hold `was`. */
export function changeAccess(id: string, was: Access, becomes: Access): Promise<Changed> {
  const body = { was: accessBody(was), becomes: accessBody(becomes) };
  return change("PUT", `${PEOPLE_URL}/${id}/access`, body, nothing);
}

/** Make the link with which someone chooses a new password. */
export function makePasswordLink(id: string): Promise<Changed<NewLink>> {
  return change("POST", `${PEOPLE_URL}/${id}/password-link`, undefined, newLink);
}

/** Shut someone out at once. */
export function deactivate(id: string): Promise<Changed> {
  return change("POST", `${PEOPLE_URL}/${id}/deactivate`, undefined, nothing);
}

/** Let someone deactivated back in. */
export function reactivate(id: string): Promise<Changed> {
  return change("POST", `${PEOPLE_URL}/${id}/reactivate`, undefined, nothing);
}

/** Forget who a deactivated account was, for good. */
export function erase(id: string, username: string): Promise<Changed> {
  return change("POST", `${PEOPLE_URL}/${id}/erase`, { username }, nothing);
}

/** The account changes just older than the one `before`; throws when they can't be read. */
export async function readOlderChanges(before: number): Promise<AccountChange[]> {
  const response = await ask("GET", `${CHANGES_URL}?before=${before}`);
  if (!response.ok) throw new Error(`The account changes answered ${response.status}`);
  return parseChanges(await response.json());
}

/** Change one's own name. */
export function changeName(name: string): Promise<Changed> {
  return change("PUT", `${ACCOUNTS_URL}/me/name`, { name }, nothing);
}

/** Change one's own password, which signs out every other browser. */
export async function changePassword(current: string, password: string): Promise<PasswordOutcome> {
  try {
    const response = await ask("PUT", `${ACCOUNTS_URL}/me/password`, { current, password });
    if (response.ok) return { kind: "changed" };
    if (response.status === 429) {
      const seconds = Number(response.headers.get("retry-after"));
      return { kind: "wait", untilMs: Date.now() + (seconds > 0 ? seconds : 60) * 1000 };
    }
    if (response.status === 422) {
      const detail = record(record(await response.json()).detail);
      return { kind: "field", field: text(detail.field), problem: text(detail.problem) };
    }
  } catch {
    // Nothing answered, or not in a way that can be read.
  }
  return { kind: "unreachable" };
}

/** Sign out in one other place. */
export function endSession(id: string): Promise<Changed> {
  return change("DELETE", `${OWN_SESSIONS_URL}/${id}`, undefined, nothing);
}

/** Sign out everywhere but here. */
export function endOtherSessions(): Promise<Changed> {
  return change("DELETE", OWN_SESSIONS_URL, undefined, nothing);
}
