import * as THREE from "three";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GroundPictures } from "./groundPictures";

const SOFIA = { latitudeDeg: 42.7, longitudeDeg: 23.3 };
/** What `ops` answers, one tile after another. */
let answer: (url: string, signal: AbortSignal) => Promise<Response>;
let asked: string[];

const picture = () => new Response("a picture");
const nasaRests = () => new Response("{}", { status: 503, headers: { "Retry-After": "300" } });

beforeEach(() => {
  asked = [];
  answer = async () => picture();
  vi.useFakeTimers();
  vi.stubGlobal("createImageBitmap", async () => ({ width: 512, height: 512, close: () => {} }));
  vi.stubGlobal("fetch", (url: string, { signal }: { signal: AbortSignal }) => {
    asked.push(url.replace("/api/ops/ground-pictures/", ""));
    return answer(url, signal);
  });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** Look at Sofia ten times a second for `seconds`, and tell each state in turn, none twice over. */
async function lookFor(pictures: GroundPictures, seconds: number) {
  const states: string[] = [];
  for (let step = 0; step < seconds * 10; step++) {
    const state = pictures.look(() => ({ places: [SOFIA], middle: SOFIA }), performance.now());
    if (states[states.length - 1] !== state) states.push(state);
    await vi.advanceTimersByTimeAsync(100);
  }
  return states;
}

const looking = () => new GroundPictures(new THREE.Vector3(1, 0, 0), false);

describe("the ground under the imager", () => {
  it("comes a coarse tile first, each asked for once", async () => {
    expect(await lookFor(looking(), 3)).toEqual(["loading", "shown"]);
    expect(asked).toEqual(["3/1/5", "7/21/90"]);
  });

  it("says that NASA isn't answering, and asks again only when ops says to", async () => {
    answer = async () => nasaRests();

    expect(await lookFor(looking(), 60)).toEqual(["loading", "no-nasa"]);
    expect(asked).toHaveLength(2);
  });

  it("says that ops isn't answering, steadily, and shows the ground soon after it is back", async () => {
    const pictures = looking();
    answer = async () => new Response("", { status: 502 });
    expect(await lookFor(pictures, 12)).toEqual(["loading", "no-ops"]);

    answer = async () => picture();

    expect(await lookFor(pictures, 6)).toEqual(["no-ops", "shown"]);
  });

  it("says so too when ops hangs, and goes on to ask for other tiles", async () => {
    // The browser gives a request up after its timeout, which fake timers don't reach.
    vi.spyOn(AbortSignal, "timeout").mockImplementation((ms) => {
      const gone = new AbortController();
      setTimeout(() => gone.abort(), ms);
      return gone.signal;
    });
    answer = (_, signal) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => reject(new Error("timed out")));
      });

    expect(await lookFor(looking(), 60)).toEqual(["loading", "no-ops"]);
    // Every 15 s given up, and 5 s of rest: three rounds in the minute, not one after another.
    expect(asked).toHaveLength(6);
    vi.restoreAllMocks();
  });

  it("tells when there is no ground in the view", () => {
    expect(looking().look(() => ({ places: [], middle: null }), 0)).toBe("none");
  });
});
