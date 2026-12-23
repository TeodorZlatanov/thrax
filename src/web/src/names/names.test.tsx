import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { isMadeBy, type MadeBy } from "./madeBy";
import { NamesProvider } from "./NamesProvider";
import { Who } from "./Who";

const MIRA: MadeBy = { account: "1", role: "operator" };
const IVO: MadeBy = { account: "2", role: "instructor" };

let names: { id: string; name: string }[];
let asked: number;

beforeEach(() => {
  vi.useFakeTimers();
  names = [{ id: "1", name: "Mira" }];
  asked = 0;
  vi.stubGlobal("fetch", async () => {
    asked += 1;
    return Response.json(names);
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

function show(by: MadeBy | null) {
  render(
    <NamesProvider>
      <p data-testid="record">
        Note
        <Who by={by} prefix=" by " />
      </p>
    </NamesProvider>,
  );
}

const record = () => screen.getByTestId("record").textContent;

it("shows the name the account has now", async () => {
  show(MIRA);
  expect(record()).toBe("Note");
  await wait(10);
  expect(record()).toBe("Note by Mira");

  names = [{ id: "1", name: "Mira Nova" }];
  await wait(30_000);
  expect(record()).toBe("Note by Mira Nova");
});

it("names nobody where nobody did it, and guesses at none", async () => {
  show(null);
  await wait(10);

  expect(record()).toBe("Note");
});

it("asks again for somebody new before it calls them a former user", async () => {
  const joined = [...names, { id: "2", name: "Ivo" }];
  vi.stubGlobal("fetch", async () => {
    asked += 1;
    return Response.json(asked === 1 ? names : joined);
  });
  const seen: (string | null)[] = [];
  show(IVO);
  for (let turn = 0; turn < 5; turn += 1) {
    seen.push(record());
    // oxlint-disable-next-line no-await-in-loop -- each turn looks at what the last one drew
    await wait(1);
  }

  expect(record()).toBe("Note by Ivo");
  expect(seen).not.toContain("Note by Former user");
});

it("says Former user for an erased account, having asked again only once", async () => {
  show(IVO);
  await wait(10);

  expect(record()).toBe("Note by Former user");
  expect(asked).toBe(2);
});

it("takes someone, nobody, and a record from before, and refuses anything else", () => {
  expect([MIRA, null, undefined].every(isMadeBy)).toBe(true);
  expect(isMadeBy({ account: "1", role: "viewer" })).toBe(false);
});
