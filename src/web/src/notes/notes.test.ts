import { describe, expect, it } from "vitest";

import { MISSING_NOTE, noteEntries } from "./notes";

const files = {
  "../../../../docs/notes/orbital-period.md": "# How long one orbit takes\n\nBody one.\n",
  "../../../../docs/notes/look-angles.md":
    "# Where the spacecraft is in a station's sky\n\n## Steps\n",
  "../../../../docs/notes/footprint-radius.md": "# How much of the Earth can see it\n\nText\n",
  "../../../../docs/notes/inertial-to-geodetic.md": "# From the inertial frame\n\nText\n",
  "../../../../docs/notes/unrelated.md": "# Not one of the five\n",
};

describe("the notes on Telemetry", () => {
  it("lists the battery, frame decoding, onboard time, solar input and temperature notes", () => {
    expect(noteEntries(files, "telemetry").map((note) => note.id)).toEqual([
      "state-of-charge",
      "frame-decoding",
      "onboard-time",
      "solar-input",
      "equilibrium-temperature",
    ]);
  });
});

describe("the notes on Subsystems", () => {
  it("lists the wheel momentum, solar input, equilibrium temperature and seized wheel notes", () => {
    expect(noteEntries(files, "subsystems").map((note) => note.id)).toEqual([
      "wheel-momentum",
      "solar-input",
      "equilibrium-temperature",
      "seized-wheel-drift",
    ]);
  });
});

describe("the notes on the Onboard Schedule", () => {
  it("lists the power budget note, then the onboard time note", () => {
    expect(noteEntries(files, "onboard-schedule").map((note) => note.id)).toEqual([
      "power-budget",
      "onboard-time",
    ]);
  });
});

describe("the notes on Ground Stations", () => {
  it("lists the link budget, range rate and Doppler, and S-band data volume notes", () => {
    expect(noteEntries(files, "ground-stations").map((note) => note.id)).toEqual([
      "link-budget",
      "range-rate-and-doppler",
      "sband-data-volume",
    ]);
  });
});

describe("the notes on Orbit Tracking", () => {
  it("lists the five milestone 1 notes in the order they were built", () => {
    expect(noteEntries(files, "orbit-tracking").map((note) => note.id)).toEqual([
      "orbital-period",
      "inertial-to-geodetic",
      "footprint-radius",
      "look-angles",
      "eclipse",
    ]);
  });

  it("takes each title from the note's first heading and drops it from the body", () => {
    const [first] = noteEntries(files, "orbit-tracking");

    expect(first.title).toBe("How long one orbit takes");
    expect(first.body).toBe("Body one.\n");
    expect(first.notebook).toBe("notebooks/orbital-period.ipynb");
  });

  it("keeps a listed note with no file, with its planned title and no body", () => {
    const eclipse = noteEntries(files, "orbit-tracking").at(-1);

    expect(eclipse).toMatchObject({ id: "eclipse", body: null });
    expect(eclipse?.title).toBe("Eclipse");
    expect(MISSING_NOTE).toBe(
      "This note hasn't been written yet. It's planned for the stage that builds this feature.",
    );
  });
});

describe("the notes on Payload", () => {
  it("lists the S-band data volume note, then the ground sample distance note", () => {
    expect(noteEntries(files, "payload").map((note) => note.id)).toEqual([
      "sband-data-volume",
      "ground-sample-distance",
    ]);
  });
});

describe("the notes on Replay", () => {
  it("lists the CatSat beacon note", () => {
    expect(noteEntries({}, "replay").map((each) => each.id)).toEqual(["catsat-beacon"]);
  });
});
