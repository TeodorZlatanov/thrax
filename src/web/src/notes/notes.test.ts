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

describe("the notes on Orbit Tracking", () => {
  it("lists the five milestone 1 notes in the order they were built", () => {
    expect(noteEntries(files).map((note) => note.id)).toEqual([
      "orbital-period",
      "inertial-to-geodetic",
      "footprint-radius",
      "look-angles",
      "eclipse",
    ]);
  });

  it("takes each title from the note's first heading and drops it from the body", () => {
    const [first] = noteEntries(files);

    expect(first.title).toBe("How long one orbit takes");
    expect(first.body).toBe("Body one.\n");
    expect(first.notebook).toBe("notebooks/orbital-period.ipynb");
  });

  it("keeps a listed note with no file, with its planned title and no body", () => {
    const eclipse = noteEntries(files).at(-1);

    expect(eclipse).toMatchObject({ id: "eclipse", body: null });
    expect(eclipse?.title).toBe("Eclipse");
    expect(MISSING_NOTE).toBe(
      "This note hasn't been written yet. It's planned for the stage that builds this feature.",
    );
  });
});
