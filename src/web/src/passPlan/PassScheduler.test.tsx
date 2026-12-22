import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { BALKAN_2, type Spacecraft } from "../mission/fleetApi";
import { FleetContext } from "../mission/useFleet";
import type { GroundStation } from "../orbit/flightDynamicsApi";
import { PassScheduler } from "./PassScheduler";
import { RECORDED_PLAN } from "./recordedPlan";

const BALKAN_1: Spacecraft = { ...BALKAN_2, noradId: 62611, name: "BALKAN-1-SIM", colour: "pink" };
const STATIONS = [{ id: "svalbard", name: "Svalbard" }] as GroundStation[];

let answer: unknown;
let refusal: string | null;
let set: unknown[];
let changed: unknown[];
let approved: unknown[];
let begun: number;
let onApproved: ReturnType<typeof vi.fn<() => void>>;

beforeEach(() => {
  vi.useFakeTimers();
  // jsdom has no modal dialogs.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  answer = RECORDED_PLAN;
  refusal = null;
  set = [];
  changed = [];
  approved = [];
  begun = 0;
  onApproved = vi.fn<() => void>();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/fd/fleet/69024/priority" && init?.method === "PUT") {
        set.push(JSON.parse(String(init.body)));
        return refusal === null
          ? Response.json({})
          : Response.json({ detail: refusal }, { status: 409 });
      }
      if (url === "/api/ops/pass-plan") return Response.json(answer);
      if (url === "/api/ops/pass-plan/change") {
        changed.push(JSON.parse(String(init?.body)));
        return new Response(null, { status: 204 });
      }
      if (url === "/api/ops/pass-plan/approve") {
        approved.push(JSON.parse(String(init?.body)));
        return refusal === null
          ? Response.json({ approved: 1, begun })
          : Response.json({ detail: refusal }, { status: 409 });
      }
      return new Response("", { status: 503 });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settle = (ms = 0) => act(async () => vi.advanceTimersByTimeAsync(ms));

async function show() {
  const fleet = {
    spacecraft: [BALKAN_2, BALKAN_1],
    lost: false,
    activate: vi.fn(),
    arrival: null,
    arrived: () => {},
    refresh: () => {},
  };
  render(
    <FleetContext value={fleet}>
      <PassScheduler stations={STATIONS} onApproved={onApproved} />
    </FleetContext>,
  );
  await settle();
}

async function choosePriority(name: string) {
  fireEvent.click(screen.getByRole("combobox", { name: "Priority of BALKAN-2-SIM" }));
  fireEvent.click(screen.getByRole("option", { name }));
  await settle();
}

it("compares each spacecraft's contact with first to arrive", async () => {
  await show();
  const row = within(screen.getByRole("row", { name: /^BALKAN-1-SIM/ }));
  expect(row.getByText("+6")).toBeTruthy();
  expect(row.getByText(/Waiting not known/)).toBeTruthy();
});

it("opens a conflict's points from its Pass on the timeline", async () => {
  await show();
  expect(screen.queryByText("Height and length")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: /^BALKAN-2-SIM, 13:00 to 13:10 UTC/ }));

  const total = within(screen.getByRole("row", { name: /^Total/ }));
  expect(total.getByText("45")).toBeTruthy();
  expect(total.getByText("58")).toBeTruthy();
});

it("sets a priority and asks for the plan again", async () => {
  await show();
  const asked = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === "/api/ops/pass-plan");
  const before = asked().length;

  await choosePriority("High");

  expect(set).toEqual([{ priority: "HIGH" }]);
  expect(asked().length).toBe(before + 1);
});

it("puts a refused priority back, with the reason", async () => {
  refusal = "BALKAN-2-SIM is retired.";
  await show();

  await choosePriority("Low");

  expect(screen.getByRole("alert").textContent).toBe("BALKAN-2-SIM is retired.");
  const priority = screen.getByRole("combobox", { name: "Priority of BALKAN-2-SIM" });
  expect(priority.textContent).toContain("Normal");
});

it("says whose Passes it waits for", async () => {
  answer = { kind: "computing", waiting_for: [62611] };
  await show();
  expect(screen.getByRole("status").textContent).toContain("BALKAN-1-SIM");
});

it("says there is nothing to plan without conflicts", async () => {
  answer = { ...RECORDED_PLAN, conflicts: [] };
  await show();
  expect(screen.getByText(/Nothing to plan/)).toBeTruthy();
});

const openConflict = () =>
  fireEvent.click(screen.getByRole("button", { name: /^BALKAN-2-SIM, 13:00 to 13:10 UTC/ }));

async function approve() {
  fireEvent.click(screen.getByRole("button", { name: "Approve plan" }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Approve plan" }));
  await settle();
}

it("gives a conflict to the other spacecraft, and back to its points", async () => {
  await show();
  openConflict();
  expect(screen.queryByRole("button", { name: "Back to the points" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Give it to BALKAN-2-SIM" }));
  await settle();
  expect(changed).toEqual([{ conflict_id: "one", spacecraft: 69024 }]);

  cleanup();
  const [conflict] = RECORDED_PLAN.conflicts;
  answer = { ...RECORDED_PLAN, conflicts: [{ ...conflict, decided_by: "hand" }] };
  await show();
  expect(screen.getByText("By hand")).toBeTruthy();
  openConflict();
  fireEvent.click(screen.getByRole("button", { name: "Back to the points" }));
  await settle();
  expect(changed.at(-1)).toEqual({ conflict_id: "one", spacecraft: null });
});

it("says what approving does before it is done, and approves what was seen", async () => {
  await show();
  expect(screen.getByText(/^No approved plan/)).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Approve plan" }));
  const dialog = screen.getByRole("dialog");
  expect(dialog.textContent).toContain("1 conflict, 0 by hand");
  expect(dialog.textContent).toContain("In 1 of them");
  expect(dialog.textContent).toContain("waiting: BALKAN-2-SIM");
  expect(approved).toEqual([]);
  fireEvent.click(within(dialog).getByRole("button", { name: "Approve plan" }));
  await settle();

  expect(approved).toEqual([
    {
      decisions: [
        { conflict_id: "one", overlap_start: "2026-12-22T13:04:00.000Z", spacecraft: 62611 },
      ],
    },
  ]);
  expect(onApproved).toHaveBeenCalledOnce();
  expect(screen.getByText("Approved. The stations follow this plan.")).toBeTruthy();
});

it("says how many overlaps had begun by the approval", async () => {
  begun = 2;
  await show();
  await approve();
  expect(screen.getByText("Approved. 2 had already begun and stay as they were.")).toBeTruthy();
});

it("says why an approval is refused", async () => {
  refusal = "The plan changed while you were looking. Check it and approve again.";
  await show();
  await approve();
  expect(screen.getByRole("alert").textContent).toBe(refusal);
  expect(onApproved).not.toHaveBeenCalled();
});

it("says until when the approved plan reaches, and what it doesn't cover", async () => {
  answer = {
    ...RECORDED_PLAN,
    approved: {
      approved_at: "2026-12-22T09:12:00Z",
      until: "2026-12-23T09:12:00Z",
      uncovered: 3,
    },
  };
  await show();
  expect(
    screen.getByText(
      "Approved 22 Dec 09:12 UTC · until 23 Dec 09:12 UTC · 3 conflicts not covered",
    ),
  ).toBeTruthy();
});
