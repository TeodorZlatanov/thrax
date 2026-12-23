import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { AccountMenu } from "./AccountMenu";
import { SessionContext } from "./useSession";

const assign = vi.fn();
const fetched = vi.fn();

beforeEach(() => {
  assign.mockClear();
  fetched.mockReset().mockResolvedValue(new Response(null, { status: 204 }));
  vi.stubGlobal("fetch", fetched);
  vi.stubGlobal("location", { assign });
  // jsdom has no modal dialogs, so these stand in for the browser's.
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) {
    this.open = true;
  });
  HTMLDialogElement.prototype.close = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function openMenu(note = "") {
  render(
    <SessionContext
      value={{ account: { id: "1", name: "Mira Nova", username: "mira" }, onlyAccountsDown: false }}
    >
      <textarea defaultValue={note} />
      <AccountMenu />
    </SessionContext>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Your account: Mira Nova" }));
}

it("signs out, and starts afresh", async () => {
  openMenu();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

  await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
  expect(fetched).toHaveBeenCalledWith(
    "/api/accounts/session",
    expect.objectContaining({ method: "DELETE" }),
  );
});

it("asks first when something typed isn't sent", () => {
  openMenu("Plana lost three Frames");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

  screen.getByRole("dialog", { name: "Sign out?" });
  expect(fetched).not.toHaveBeenCalled();
});

it("says when it can't sign out, and stays", async () => {
  fetched.mockRejectedValue(new TypeError("Failed to fetch"));
  openMenu();
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));

  await screen.findByText("Couldn't reach Thrax's accounts. Try again.");
  expect(assign).not.toHaveBeenCalled();
});

it("closes on Esc and gives the button the focus back", () => {
  openMenu();
  fireEvent.keyDown(document, { key: "Escape" });

  expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  expect(document.activeElement).toBe(
    screen.getByRole("button", { name: "Your account: Mira Nova" }),
  );
});
