import { describe, expect, it } from "vitest";

import { noteEntries } from "./notes";

/** A note file for each id, keyed the way the bundling glob keys them. */
function noteFiles(...ids: string[]): Record<string, string> {
  return Object.fromEntries(ids.map((id) => [`notes/${id}.md`, `# Title of ${id}\n\nBody.\n`]));
}

const EVERY_NOTE = noteFiles(
  "orbital-period",
  "inertial-to-geodetic",
  "footprint-radius",
  "look-angles",
  "eclipse",
  "state-of-charge",
  "frame-decoding",
  "onboard-time",
  "solar-input",
  "equilibrium-temperature",
  "wheel-momentum",
  "seized-wheel-drift",
  "power-budget",
  "link-budget",
  "range-rate-and-doppler",
  "sband-data-volume",
  "ground-sample-distance",
  "catsat-beacon",
  "command-packet",
  "reading-the-quaternion",
);

describe("the notes on Telemetry", () => {
  it("lists the battery, frame, onboard time, solar input, temperature and quaternion notes", () => {
    expect(noteEntries(EVERY_NOTE, "telemetry").map((note) => note.id)).toEqual([
      "state-of-charge",
      "frame-decoding",
      "onboard-time",
      "solar-input",
      "equilibrium-temperature",
      "reading-the-quaternion",
    ]);
  });
});

describe("the notes on Commanding", () => {
  it("lists the Command packet note, then how to read the quaternion", () => {
    expect(noteEntries(EVERY_NOTE, "commanding").map((note) => note.id)).toEqual([
      "command-packet",
      "reading-the-quaternion",
    ]);
  });
});

describe("the notes on Attitude", () => {
  it("lists the solar input note, then how to read the quaternion", () => {
    expect(noteEntries(EVERY_NOTE, "attitude").map((note) => note.id)).toEqual([
      "solar-input",
      "reading-the-quaternion",
    ]);
  });
});

describe("the notes on Subsystems", () => {
  it("lists the wheel momentum, solar input, equilibrium temperature and seized wheel notes", () => {
    expect(noteEntries(EVERY_NOTE, "subsystems").map((note) => note.id)).toEqual([
      "wheel-momentum",
      "solar-input",
      "equilibrium-temperature",
      "seized-wheel-drift",
    ]);
  });
});

describe("the notes on the Onboard Schedule", () => {
  it("lists the power budget note, then the onboard time note", () => {
    expect(noteEntries(EVERY_NOTE, "onboard-schedule").map((note) => note.id)).toEqual([
      "power-budget",
      "onboard-time",
    ]);
  });
});

describe("the notes on Ground Stations", () => {
  it("lists the link budget, range rate and Doppler, and S-band data volume notes", () => {
    expect(noteEntries(EVERY_NOTE, "ground-stations").map((note) => note.id)).toEqual([
      "link-budget",
      "range-rate-and-doppler",
      "sband-data-volume",
    ]);
  });
});

describe("the notes on Orbit Tracking", () => {
  it("lists its five notes in the order they were built", () => {
    expect(noteEntries(EVERY_NOTE, "orbit-tracking").map((note) => note.id)).toEqual([
      "orbital-period",
      "inertial-to-geodetic",
      "footprint-radius",
      "look-angles",
      "eclipse",
    ]);
  });

  it("takes each title from the note's first heading and drops it from the body", () => {
    const files = {
      "notes/orbital-period.md": "# How long one orbit takes\n\nBody one.\n",
      "notes/unrelated.md": "# Not one of the five\n",
    };
    const [first] = noteEntries(files, "orbit-tracking");

    expect(first.title).toBe("How long one orbit takes");
    expect(first.body).toBe("Body one.\n");
    expect(first.notebook).toBe("notebooks/orbital-period.ipynb");
  });

  it("leaves out a listed note whose file isn't present", () => {
    const files = noteFiles("orbital-period", "look-angles");

    expect(noteEntries(files, "orbit-tracking").map((note) => note.id)).toEqual([
      "orbital-period",
      "look-angles",
    ]);
  });
});

describe("the notes on Payload", () => {
  it("lists the S-band data volume note, then the ground sample distance note", () => {
    expect(noteEntries(EVERY_NOTE, "payload").map((note) => note.id)).toEqual([
      "sband-data-volume",
      "ground-sample-distance",
    ]);
  });
});

describe("the notes on Replay", () => {
  it("lists the CatSat beacon note", () => {
    expect(noteEntries(EVERY_NOTE, "replay").map((note) => note.id)).toEqual(["catsat-beacon"]);
  });
});

describe("a screen with no note files", () => {
  it("has no notes, so it shows no notes button", () => {
    expect(noteEntries({}, "telemetry")).toEqual([]);
  });
});
