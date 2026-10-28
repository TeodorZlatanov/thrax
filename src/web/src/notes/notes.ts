/** One note in the notes drawer; `body` is null when its file hasn't been written. */
export type NoteEntry = { id: string; title: string; notebook: string; body: string | null };

/** What the drawer says for a listed note whose file is missing. */
export const MISSING_NOTE =
  "This note hasn't been written yet. It's planned for the stage that builds this feature.";

// The notes behind Orbit Tracking, in the order they were built. The title here is used only
// while a note's file is missing; otherwise its own first heading is.
const ORBIT_TRACKING_NOTES = [
  { id: "orbital-period", plannedTitle: "Orbital period" },
  { id: "inertial-to-geodetic", plannedTitle: "Inertial frame to latitude and longitude" },
  { id: "footprint-radius", plannedTitle: "Footprint radius" },
  { id: "look-angles", plannedTitle: "Look angles" },
  { id: "eclipse", plannedTitle: "Eclipse" },
];

const TITLE = /^# (.+)\n+/;

/** The notes for Orbit Tracking from the bundled `docs/notes` files, keyed by import path. */
export function noteEntries(files: Record<string, string>): NoteEntry[] {
  const byId = new Map(
    Object.entries(files).map(([path, text]) => [
      path.split("/").at(-1)?.replace(/\.md$/, ""),
      text,
    ]),
  );
  return ORBIT_TRACKING_NOTES.map(({ id, plannedTitle }) => {
    const text = byId.get(id);
    const title = text?.match(TITLE)?.[1];
    return {
      id,
      title: title ?? plannedTitle,
      notebook: `notebooks/${id}.ipynb`,
      body: text === undefined ? null : text.replace(TITLE, ""),
    };
  });
}

/** The notes as built into the page, so the drawer opens without loading anything. */
export const BUNDLED_NOTES = noteEntries(
  import.meta.glob<string>("../../../../docs/notes/*.md", {
    query: "?raw",
    import: "default",
    eager: true,
  }),
);
