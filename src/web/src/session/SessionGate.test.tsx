import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { askThrax } from "./askThrax";
import { OnlyFor, RoleReason } from "./OnlyFor";
import { SessionGate } from "./SessionGate";
import { useSession } from "./useSession";

/** As the accounts service writes them. */
const MIRA = {
  id: "1",
  name: "Mira",
  username: "mira",
  roles: ["operator", "instructor"],
  acting_as: "operator",
};
const IVO = { id: "2", name: "Ivo", username: "ivo", roles: ["operator"], acting_as: "operator" };

/** The accounts service: who is signed in, and what each form answers. */
const service = {
  account: null as typeof MIRA | null,
  firstAccountNeeded: false,
  down: false,
  /** The status every other service answers with; null follows the session. */
  refuses: null as number | null,
  answers: {} as Record<string, () => Response>,
  sent: [] as { path: string; body: unknown }[],
};

function answer(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers });
}

const assign = vi.fn();
const replace = vi.fn();

function openAt(address: string): void {
  const url = new URL(address, "http://localhost:8080");
  vi.stubGlobal("location", {
    origin: url.origin,
    pathname: url.pathname,
    search: url.search,
    hash: url.hash,
    assign,
    replace,
  });
}

beforeEach(() => {
  Object.assign(service, { account: null, firstAccountNeeded: false, down: false, refuses: null });
  service.answers = {};
  service.sent = [];
  assign.mockClear();
  replace.mockClear();
  localStorage.clear();
  openAt("/commanding");
  // jsdom lays nothing out, so the globe never learns its size and draws nothing.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  // jsdom has no modal dialogs, so these stand in for the browser's.
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.open = false;
  });
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (service.down) throw new TypeError("Failed to fetch");
    const path = url.replace("/api/accounts/", "");
    if (path === "session" && init?.method === undefined) {
      return answer(200, {
        account: service.account,
        first_account_needed: service.firstAccountNeeded,
      });
    }
    if (url.startsWith("/api/accounts/")) {
      service.sent.push({ path, body: JSON.parse(String(init?.body)) });
      return service.answers[path]();
    }
    return answer(service.refuses ?? (service.account ? 200 : 401), {});
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function Screen() {
  const [note, setNote] = useState("");
  return (
    <>
      <p>Signed in as {useSession().account?.name}</p>
      <textarea aria-label="Note" value={note} onChange={(event) => setNote(event.target.value)} />
      <button type="button" onClick={() => void askThrax("/api/ops/logbook/notes")}>
        Save note
      </button>
      <OnlyFor role="operator">
        <button type="button">Release queue</button>
      </OnlyFor>
      <RoleReason role="operator" />
    </>
  );
}

function open() {
  render(
    <SessionGate>
      <Screen />
    </SessionGate>,
  );
}

function type(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
}

describe("signed out", () => {
  it("shows the sign-in page and nothing of the screen", async () => {
    open();

    await screen.findByRole("heading", { name: "Sign in" });
    expect(screen.queryByLabelText("Note")).toBeNull();
    expect(document.activeElement).toBe(screen.getByLabelText("Username"));
  });

  it("says an empty field is empty, and goes to it", async () => {
    open();
    await screen.findByRole("heading", { name: "Sign in" });
    type("Username", "mira");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(screen.getByRole("alert").textContent).toBe("Enter your password.");
    expect(document.activeElement).toBe(screen.getByLabelText("Password"));
    expect(service.sent).toEqual([]);
  });

  it("keeps the username after a wrong password, and opens the screen after a right one", async () => {
    service.answers.session = () => answer(401, { detail: "Wrong username or password." });
    open();
    await screen.findByRole("heading", { name: "Sign in" });
    type("Username", "mira");
    type("Password", "a guess");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Wrong username or password.");
    expect((screen.getByLabelText("Username") as HTMLInputElement).value).toBe("mira");
    expect((screen.getByLabelText("Password") as HTMLInputElement).value).toBe("");

    service.answers.session = () => answer(200, { account: MIRA });
    type("Password", "the right one");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await screen.findByText("Signed in as Mira");
    expect(assign).not.toHaveBeenCalled();
  });

  it("counts down after too many tries", async () => {
    service.answers.session = () => answer(429, {}, { "retry-after": "600" });
    open();
    await screen.findByRole("heading", { name: "Sign in" });
    type("Username", "mira");
    type("Password", "a guess");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await screen.findByText(/^(10:00|9:59)$/);
    expect(screen.getByRole("button", { name: "Sign in" })).toHaveProperty("disabled", true);
  });

  it("makes the first account when there is none, and shows a refused field", async () => {
    service.firstAccountNeeded = true;
    service.answers["first-account"] = () =>
      answer(422, { detail: { field: "password", problem: "Use at least 12 characters." } });
    open();
    await screen.findByRole("heading", { name: "Create the first account" });
    type("Name", "Mira");
    type("Username", "mira");
    type("Password", "short");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Use at least 12 characters.");
    expect((screen.getByLabelText("Password") as HTMLInputElement).value).toBe("short");
    service.answers["first-account"] = () => answer(201, { account: MIRA });
    type("Password", "a quiet night");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByText("Signed in as Mira");
  });

  it("asks to sign in when somebody else made the first account meanwhile", async () => {
    service.firstAccountNeeded = true;
    service.answers["first-account"] = () => answer(409, {});
    open();
    await screen.findByRole("heading", { name: "Create the first account" });
    type("Name", "Mira");
    type("Username", "mira");
    type("Password", "a quiet night");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    await screen.findByRole("heading", { name: "Sign in" });
    screen.getByText("The first account exists now. Sign in, or ask for an invitation.");
  });

  it("goes on to Yamcs's web interface when that was asked for", async () => {
    openAt("/?then=%2Fyamcs%2Flinks%3Fc%3Dthrax");
    service.account = MIRA;
    open();

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/yamcs/links?c=thrax"));
  });

  it("says that accounts can't be checked, and recovers", async () => {
    vi.useFakeTimers();
    service.down = true;
    open();
    await act(() => vi.advanceTimersByTimeAsync(2_500));
    screen.getByText("Thrax can't check accounts right now. Retrying.");
    expect(screen.getByRole("button", { name: "Sign in" })).toHaveProperty("disabled", true);

    service.down = false;
    await act(() => vi.advanceTimersByTimeAsync(2_500));
    expect(screen.getByRole("button", { name: "Sign in" })).toHaveProperty("disabled", false);
  });
});

describe("a session that ends while working", () => {
  async function openAndType() {
    service.account = MIRA;
    open();
    await screen.findByText("Signed in as Mira");
    type("Note", "Plana lost three Frames");
    service.account = null;
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));
    await screen.findByRole("dialog", { name: "Your session ended" });
  }

  it("asks to sign in over the screen, and keeps what was typed", async () => {
    await openAndType();
    expect(document.activeElement).toBe(screen.getByLabelText("Password"));
    service.answers.session = () => {
      service.account = MIRA;
      return answer(200, { account: MIRA });
    };
    type("Password", "a quiet night");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((screen.getByLabelText("Note") as HTMLTextAreaElement).value).toBe(
      "Plana lost three Frames",
    );
    expect(assign).not.toHaveBeenCalled();
  });

  it("can't be closed, not even with a second Esc", async () => {
    await openAndType();

    // `fireEvent` answers false for an event whose default was prevented.
    expect(fireEvent.keyDown(screen.getByLabelText("Password"), { key: "Escape" })).toBe(false);
    screen.getByRole("dialog", { name: "Your session ended" });
  });

  it("starts afresh when somebody else signs in there", async () => {
    await openAndType();
    service.answers.session = () => answer(200, { account: IVO });
    type("Username", "ivo");
    type("Password", "another night");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(screen.queryByLabelText("Note")).toBeNull();
  });
});

describe("while sessions can't be checked", () => {
  function ShowsWhatIsDown() {
    return <p>{useSession().onlyAccountsDown ? "Only accounts are down" : "Nothing is known"}</p>;
  }

  async function openThenLose(down: () => void) {
    vi.useFakeTimers();
    service.account = MIRA;
    render(
      <SessionGate>
        <ShowsWhatIsDown />
      </SessionGate>,
    );
    await act(() => vi.advanceTimersByTimeAsync(100));
    down();
    await act(() => vi.advanceTimersByTimeAsync(13_000));
    screen.getByText("Thrax can't check sessions right now. Retrying.");
  }

  it("keeps the screen, and knows the services run when the proxy answers", async () => {
    await openThenLose(() => {
      vi.stubGlobal("fetch", async () => new Response("", { status: 503 }));
    });

    screen.getByText("Only accounts are down");
  });

  it("doesn't claim they run when nothing answers", async () => {
    await openThenLose(() => {
      service.down = true;
    });

    screen.getByText("Nothing is known");
  });
});

describe("roles", () => {
  const usable = () => screen.getByText("Release queue").matches(":not(:disabled)");

  async function openAs(roles: string[], actingAs: string) {
    service.account = { ...MIRA, roles, acting_as: actingAs };
    open();
    await screen.findByText("Signed in as Mira");
  }

  it("lets an Operator act, and says nothing about it", async () => {
    await openAs(["operator"], "operator");

    expect(usable()).toBe(true);
    expect(screen.queryByText(/Operator/)).toBeNull();
  });

  it("tells a Viewer who can", async () => {
    await openAs([], "viewer");

    expect(usable()).toBe(false);
    screen.getByText("Only an Operator can do this.");
    expect(screen.queryByRole("button", { name: "Switch" })).toBeNull();
  });

  it("switches someone who holds the role, and keeps what they typed", async () => {
    await openAs(["operator", "instructor"], "instructor");
    type("Note", "Seen at AOS");
    expect(usable()).toBe(false);
    screen.getByText(/Needs Operator\. You're acting as Instructor\./);
    service.answers["session/role"] = () => {
      service.account = MIRA;
      return answer(200, { account: MIRA });
    };
    fireEvent.click(screen.getByRole("button", { name: "Switch" }));

    await waitFor(() => expect(usable()).toBe(true));
    expect(service.sent).toEqual([{ path: "session/role", body: { role: "operator" } }]);
    expect((screen.getByLabelText("Note") as HTMLTextAreaElement).value).toBe("Seen at AOS");
    expect(screen.queryByText("Your roles changed.")).toBeNull();
  });

  it("says when a role was taken away, at the next thing refused", async () => {
    await openAs(["operator"], "operator");
    service.account = { ...MIRA, roles: [], acting_as: "viewer" };
    service.refuses = 403;
    fireEvent.click(screen.getByRole("button", { name: "Save note" }));

    await screen.findByText("Your roles changed.");
    expect(usable()).toBe(false);
  });
});

describe("a password link", () => {
  it("changes the password of its account", async () => {
    openAt("/link#secret");
    service.answers["links/look"] = () => answer(200, { kind: "password", username: "mira" });
    service.answers["links/password"] = () => answer(200, { account: MIRA });
    open();
    await screen.findByText(/^For mira\./);
    type("Password", "a second quiet night");
    fireEvent.click(screen.getByRole("button", { name: "Save password" }));

    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(service.sent.at(-1)).toEqual({
      path: "links/password",
      body: { token: "secret", password: "a second quiet night" },
    });
  });

  it("says when it no longer works", async () => {
    openAt("/link#used");
    service.answers["links/look"] = () => answer(410, {});
    open();

    await screen.findByRole("heading", { name: "This link no longer works" });
  });
});

describe("an invitation", () => {
  const INVITATION = {
    kind: "invitation",
    invited_by: "Mira",
    access: { is_operator: true, is_instructor: false, manages_accounts: true },
  };

  it("says who invited them and as what, and keeps a taken username to be changed", async () => {
    openAt("/link#secret");
    service.answers["links/look"] = () => answer(200, INVITATION);
    service.answers["links/join"] = () =>
      answer(422, { detail: { field: "username", problem: "That username is taken." } });
    open();
    await screen.findByText("Mira invited you as Operator and Account manager.");
    expect(document.activeElement).toBe(screen.getByLabelText("Name"));
    type("Name", "Ivo");
    type("Username", "mira");
    type("Password", "over the south pole");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect((await screen.findByRole("alert")).textContent).toBe("That username is taken.");

    service.answers["links/join"] = () => answer(201, { account: IVO });
    type("Username", "ivo");
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(service.sent.at(-1)).toEqual({
      path: "links/join",
      body: { token: "secret", name: "Ivo", username: "ivo", password: "over the south pole" },
    });
  });
});
