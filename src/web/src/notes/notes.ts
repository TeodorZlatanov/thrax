import type { Screen } from "../shell/screens";

/** One note in the notes drawer; `body` is null when its file hasn't been written. */
export type NoteEntry = { id: string; title: string; notebook: string; body: string | null };

/** What the drawer says for a listed note whose file is missing. */
export const MISSING_NOTE =
  "This note hasn't been written yet. It's planned for the stage that builds this feature.";

// The notes behind each screen, in the order they were built. The title here is used only
// while a note's file is missing; otherwise its own first heading is.
const SCREEN_NOTES: Record<Screen, { id: string; plannedTitle: string }[]> = {
  // Mission Overview only sums up, and the Logbook is a record, so neither has a "?" or notes.
  "mission-overview": [],
  logbook: [],
  // Anomalies are a record of an investigation; no formula comes with them.
  anomalies: [],
  // The Instructor screen steers a run and S14 reviews it; neither teaches a formula.
  instructor: [],
  debriefs: [],
  payload: [
    { id: "sband-data-volume", plannedTitle: "How much an S-band Pass brings down" },
    { id: "ground-sample-distance", plannedTitle: "How sharp an Image is" },
  ],
  replay: [{ id: "catsat-beacon", plannedTitle: "Reading a real CatSat beacon by hand" }],
  alarms: [{ id: "time-to-limit", plannedTitle: "Time to a limit" }],
  // No formula comes with Procedures; their Command steps are the Commands this note encodes.
  procedures: [{ id: "command-packet", plannedTitle: "Encoding a Command" }],
  "orbit-tracking": [
    { id: "orbital-period", plannedTitle: "Orbital period" },
    { id: "inertial-to-geodetic", plannedTitle: "Inertial frame to latitude and longitude" },
    { id: "footprint-radius", plannedTitle: "Footprint radius" },
    { id: "look-angles", plannedTitle: "Look angles" },
    { id: "eclipse", plannedTitle: "Eclipse" },
  ],
  telemetry: [
    { id: "state-of-charge", plannedTitle: "State of charge" },
    { id: "frame-decoding", plannedTitle: "Decoding a Frame" },
    { id: "onboard-time", plannedTitle: "Onboard time" },
    { id: "solar-input", plannedTitle: "What the arrays take in" },
    { id: "equilibrium-temperature", plannedTitle: "How warm the solar array gets" },
  ],
  subsystems: [
    { id: "wheel-momentum", plannedTitle: "Filling and emptying a reaction wheel" },
    { id: "solar-input", plannedTitle: "What the arrays take in" },
    { id: "equilibrium-temperature", plannedTitle: "How warm the solar array gets" },
    { id: "seized-wheel-drift", plannedTitle: "How fast pointing goes when a wheel seizes" },
  ],
  "ground-stations": [
    { id: "link-budget", plannedTitle: "Link budget" },
    { id: "range-rate-and-doppler", plannedTitle: "Range rate and Doppler shift" },
    { id: "sband-data-volume", plannedTitle: "How much an S-band Pass brings down" },
  ],
  commanding: [{ id: "command-packet", plannedTitle: "Encoding a Command" }],
  "onboard-schedule": [
    { id: "power-budget", plannedTitle: "The power budget with a transmit schedule" },
    { id: "onboard-time", plannedTitle: "Onboard time" },
  ],
};

const TITLE = /^# (.+)\n+/;

/** The notes behind `screen` from the `docs/notes` files, keyed by import path. */
export function noteEntries(files: Record<string, string>, screen: Screen): NoteEntry[] {
  const byId = new Map(
    Object.entries(files).map(([path, text]) => [
      path.split("/").at(-1)?.replace(/\.md$/, ""),
      text,
    ]),
  );
  return SCREEN_NOTES[screen].map(({ id, plannedTitle }) => {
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

// Built into the page, so the drawer opens without loading anything.
const BUNDLED_FILES = import.meta.glob<string>("../../../../docs/notes/*.md", {
  query: "?raw",
  import: "default",
  eager: true,
});

/** The notes behind `screen`, from the files built into the page. */
export function bundledNotes(screen: Screen): NoteEntry[] {
  return noteEntries(BUNDLED_FILES, screen);
}
