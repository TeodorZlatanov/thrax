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

beforeEach(() => {
  vi.useFakeTimers();
  answer = RECORDED_PLAN;
  refusal = null;
  set = [];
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
      <PassScheduler stations={STATIONS} />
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
