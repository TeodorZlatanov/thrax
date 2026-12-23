import type { Screen } from "../shell/screens";

/** One note in the notes drawer, titled by its file's first heading. */
export type NoteEntry = { id: string; title: string; notebook: string; body: string };

// The notes behind each screen, in the order they were built. A note whose file isn't present
// is left out, and a screen with none shows no notes button.
const SCREEN_NOTES: Record<Screen, string[]> = {
  // Mission Overview only sums up, and the Logbook is a record, so neither has a "?" or notes.
  "mission-overview": [],
  logbook: [],
  // Anomalies are a record of an investigation; no formula comes with them.
  anomalies: [],
  // The Instructor screen steers a run and S14 reviews it; neither teaches a formula.
  instructor: [],
  accounts: [],
  "your-account": [],
  debriefs: [],
  spacecraft: ["sixteen-u"],
  payload: ["sband-data-volume", "ground-sample-distance"],
  replay: ["catsat-beacon"],
  alarms: ["time-to-limit"],
  // No formula comes with Procedures; their Command steps are the Commands this note encodes.
  procedures: ["command-packet"],
  "orbit-tracking": [
    "orbital-period",
    "inertial-to-geodetic",
    "footprint-radius",
    "look-angles",
    "eclipse",
  ],
  attitude: ["solar-input", "reading-the-quaternion"],
  telemetry: [
    "state-of-charge",
    "frame-decoding",
    "onboard-time",
    "solar-input",
    "equilibrium-temperature",
    "reading-the-quaternion",
  ],
  subsystems: ["wheel-momentum", "solar-input", "equilibrium-temperature", "seized-wheel-drift"],
  "ground-stations": ["link-budget", "range-rate-and-doppler", "sband-data-volume"],
  "pass-scheduler": ["pass-points"],
  commanding: ["command-packet", "reading-the-quaternion"],
  "onboard-schedule": ["power-budget", "onboard-time"],
};

const TITLE = /^# (.+)\n+/;

/** The notes behind `screen` that have a file among `files`, keyed by import path. */
export function noteEntries(files: Record<string, string>, screen: Screen): NoteEntry[] {
  const byId = new Map(
    Object.entries(files).map(([path, text]) => [
      path.split("/").at(-1)?.replace(/\.md$/, ""),
      text,
    ]),
  );
  return SCREEN_NOTES[screen].flatMap((id) => {
    const text = byId.get(id);
    if (text === undefined) return [];
    return [
      {
        id,
        title: text.match(TITLE)?.[1] ?? id,
        notebook: `notebooks/${id}.ipynb`,
        body: text.replace(TITLE, ""),
      },
    ];
  });
}

// Built into the page, so the drawer opens without loading anything. The folder is local and
// git-ignored; where it is absent the glob finds nothing and no screen shows a notes button.
const BUNDLED_FILES = import.meta.glob<string>("../../../../docs/notes/*.md", {
  query: "?raw",
  import: "default",
  eager: true,
});

/** The notes behind `screen`, from the files built into the page. */
export function bundledNotes(screen: Screen): NoteEntry[] {
  return noteEntries(BUNDLED_FILES, screen);
}
