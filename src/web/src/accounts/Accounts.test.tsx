import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { SignedInAccount } from "../session/sessionApi";
import { SessionContext } from "../session/useSession";
import { Accounts } from "./Accounts";
import { YourAccount } from "./YourAccount";

const OPERATOR = { is_operator: true, is_instructor: false, manages_accounts: false };
const EVERYTHING = { is_operator: true, is_instructor: true, manages_accounts: true };

function person(id: string, name: string, access = OPERATOR, active = true) {
  return {
    id,
    name,
    username: name.toLowerCase(),
    access,
    active,
    last_seen_at: "2026-12-23T09:12:00Z",
  };
}

const HERE = {
  id: "s1",
  browser: "Firefox on Linux",
  started_at: "2026-12-23T09:00:00Z",
  last_used_at: "2026-12-23T09:12:00Z",
  this_browser: true,
};

/** The accounts service: what each address reads, and what each change answers. */
const service = {
  reads: {} as Record<string, unknown>,
  answers: {} as Record<string, () => Response>,
  sent: [] as { action: string; body: unknown }[],
};
const checkNow = vi.fn();
const copied = vi.fn(async (_text: string) => {});

function answer(status: number, body: unknown = null): Response {
  return new Response(body === null ? null : JSON.stringify(body), { status });
}

beforeEach(() => {
  service.reads = {
    people: [person("1", "Mira", EVERYTHING), person("2", "Ivo")],
    invitations: [],
    changes: [],
    "me/sessions": [HERE],
  };
  service.answers = {};
  service.sent = [];
  checkNow.mockClear();
  copied.mockClear();
  vi.stubGlobal("navigator", { clipboard: { writeText: copied } });
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn();
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = url.replace("/api/accounts/", "");
    const method = init?.method ?? "GET";
    if (method === "GET") return answer(200, service.reads[path]);
    const action = `${method} ${path}`;
    service.sent.push({ action, body: init?.body ? JSON.parse(String(init.body)) : null });
    return service.answers[action]?.() ?? answer(204);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const onLeave = vi.fn();
const onOpenYours = vi.fn();

function openAs(managesAccounts: boolean, shown: React.ReactNode) {
  const account: SignedInAccount = {
    id: "1",
    name: "Mira",
    username: "mira",
    roles: ["operator", "instructor"],
    actingAs: "operator",
    managesAccounts,
  };
  render(
    <SessionContext value={{ account, onlyAccountsDown: false, actAs: async () => true, checkNow }}>
      {shown}
    </SessionContext>,
  );
}

function openAccounts(managesAccounts = true) {
  openAs(managesAccounts, <Accounts onLeave={onLeave} onOpenYours={onOpenYours} />);
}

async function openPerson(name: string) {
  fireEvent.click(await screen.findByRole("button", { name }));
}

const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

it("is only for Account managers", () => {
  openAccounts(false);

  screen.getByText("This screen is for Account managers.");
  fireEvent.click(button("Open Mission Overview"));
  expect(onLeave).toHaveBeenCalled();
});

it("gives someone other roles, from what they held when it was opened", async () => {
  openAccounts();
  await openPerson("Ivo");
  expect(button("Save").disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("Instructor"));
  fireEvent.click(button("Save"));

  await waitFor(() => expect(button("Save").disabled).toBe(true));
  expect(service.sent).toEqual([
    {
      action: "PUT people/2/access",
      body: { was: OPERATOR, becomes: { ...OPERATOR, is_instructor: true } },
    },
  ]);
});

it("shows the new values when somebody else changed the account meanwhile", async () => {
  openAccounts();
  await openPerson("Ivo");
  fireEvent.click(screen.getByLabelText("Account manager"));
  service.answers["PUT people/2/access"] = () => {
    const changed = { ...OPERATOR, is_operator: false, is_instructor: true };
    service.reads.people = [person("1", "Mira", EVERYTHING), person("2", "Ivo", changed)];
    return answer(409, { detail: "This account changed. Check it and save again." });
  };
  fireEvent.click(button("Save"));

  await screen.findByText("This account changed. Check it and save again.");
  const isChecked = (label: string) => (screen.getByLabelText(label) as HTMLInputElement).checked;
  await waitFor(() => expect(isChecked("Instructor")).toBe(true));
  expect(isChecked("Operator")).toBe(false);
  expect(isChecked("Account manager")).toBe(false);
});

it("lets nobody change their own roles, and leads to their own account", async () => {
  openAccounts();
  await openPerson("Mira");

  expect(screen.getByLabelText("Operator").matches(":disabled")).toBe(true);
  expect(screen.queryByRole("button", { name: "Deactivate" })).toBeNull();
  screen.getByText("Another Account manager has to change yours.");
  fireEvent.click(button("Your account"));
  expect(onOpenYours).toHaveBeenCalled();
});

it("deactivates only once it is confirmed", async () => {
  openAccounts();
  await openPerson("Ivo");
  fireEvent.click(button("Deactivate"));
  const dialog = screen.getByRole("dialog", { name: "Deactivate Ivo?" });
  expect(service.sent).toEqual([]);
  service.reads.people = [person("1", "Mira", EVERYTHING), person("2", "Ivo", OPERATOR, false)];
  fireEvent.click(within(dialog).getByRole("button", { name: "Deactivate" }));

  await screen.findByRole("button", { name: "Reactivate" });
  screen.getByText("Deactivated");
  expect(service.sent[0].action).toBe("POST people/2/deactivate");
});

it("erases a deactivated account once its username is typed", async () => {
  service.reads.people = [person("1", "Mira", EVERYTHING), person("2", "Ivo", OPERATOR, false)];
  openAccounts();
  await openPerson("Ivo");
  fireEvent.click(button("Erase"));
  const dialog = within(screen.getByRole("dialog", { name: "Erase Ivo?" }));
  const confirm = dialog.getByRole("button", { name: "Erase" }) as HTMLButtonElement;
  expect(confirm.disabled).toBe(true);
  fireEvent.change(dialog.getByRole("textbox"), { target: { value: "ivo" } });
  fireEvent.click(confirm);

  await waitFor(() =>
    expect(service.sent).toEqual([{ action: "POST people/2/erase", body: { username: "ivo" } }]),
  );
});

it("makes an invitation, shows its link once, and copies it", async () => {
  openAccounts();
  await screen.findByRole("button", { name: "Ivo" });
  fireEvent.click(button("Invite"));
  fireEvent.click(screen.getByLabelText("Operator"));
  service.answers["POST invitations"] = () =>
    answer(201, { token: "secret", expires_at: "2026-12-30T09:12:00Z" });
  fireEvent.click(button("Make link"));

  const link = (await screen.findByLabelText("Invitation link")) as HTMLInputElement;
  expect(link.value).toMatch(/\/link#secret$/);
  screen.getByText(/It works once, until 30 Dec 09:12 UTC\. You won't see it again\./);
  await act(async () => fireEvent.click(button("Copy")));
  expect(copied).toHaveBeenCalledWith(link.value);
  button("Copied");
  fireEvent.click(button("Done"));
  expect(screen.queryByLabelText("Invitation link")).toBeNull();
  expect(service.sent).toEqual([{ action: "POST invitations", body: OPERATOR }]);
});

it("says when a change can't reach the service", async () => {
  service.reads.invitations = [
    { id: "7", access: OPERATOR, made_by: "Mira", expires_at: "2026-12-30T09:12:00Z" },
  ];
  service.answers["DELETE invitations/7"] = () => answer(502);
  openAccounts();
  fireEvent.click(await screen.findByRole("button", { name: "Cancel the invitation as Operator" }));

  await screen.findByText("Couldn't reach Thrax's accounts. Try again.");
});

it("changes one's own name, and has it shown everywhere", async () => {
  openAs(false, <YourAccount />);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: " Mira Nova " } });
  fireEvent.click(button("Save name"));

  await screen.findByText("Name changed.");
  expect(service.sent).toEqual([{ action: "PUT me/name", body: { name: " Mira Nova " } }]);
  expect(checkNow).toHaveBeenCalled();
  await screen.findByText("You aren't signed in anywhere else.");
});

it("changes the password, and points at a wrong one", async () => {
  openAs(false, <YourAccount />);
  fireEvent.click(button("Change password"));
  expect(screen.getByRole("alert").textContent).toBe("Enter your current password.");
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "a guess" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a quiet night" } });
  service.answers["PUT me/password"] = () =>
    answer(422, { detail: { field: "current", problem: "That isn't your current password." } });
  fireEvent.click(button("Change password"));

  expect((await screen.findByRole("alert")).textContent).toBe("That isn't your current password.");
  expect(document.activeElement).toBe(screen.getByLabelText("Current password"));
  delete service.answers["PUT me/password"];
  fireEvent.click(button("Change password"));
  await screen.findByText("Password changed. You were signed out everywhere else.");
  expect((screen.getByLabelText("New password") as HTMLInputElement).value).toBe("");
});

it("signs out another browser, or all of them", async () => {
  service.reads["me/sessions"] = [
    HERE,
    { ...HERE, id: "s2", browser: "Chrome on Windows", this_browser: false },
  ];
  openAs(false, <YourAccount />);
  fireEvent.click(await screen.findByRole("button", { name: "Sign out Chrome on Windows" }));
  await waitFor(() => expect(button("Sign out everywhere else").disabled).toBe(false));
  fireEvent.click(button("Sign out everywhere else"));

  await waitFor(() =>
    expect(service.sent.map((each) => each.action)).toEqual([
      "DELETE me/sessions/s2",
      "DELETE me/sessions",
    ]),
  );
});
