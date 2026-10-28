import type { CurrentElementSet, NoOrbitData } from "./flightDynamicsApi";

/** The badge's status colour; every level also carries words, never colour alone. */
export type BadgeLevel = "nominal" | "warning" | "alarm" | "inactive";

/** One line of the badge: plain, in the badge's level colour, or amber whatever the level. */
export type BadgeLine = { text: string; tone: "plain" | "level" | "warning" };

/** What the orbit data badge shows: its level, from the element set's staleness, and its lines. */
export type OrbitDataBadge = { level: BadgeLevel; lines: BadgeLine[] };

function utcDateAndMinute(iso: string): string {
  return new Date(iso).toISOString().slice(0, 16).replace("T", " ");
}

function utcMinute(iso: string): string {
  return new Date(iso).toISOString().slice(11, 16);
}

/** Word the orbit data badge for what Flight Dynamics reports, as the app flow words it. */
export function orbitDataBadge(current: CurrentElementSet | NoOrbitData): OrbitDataBadge {
  if (current.kind === "no_orbit_data") {
    const retry = utcMinute(current.next_fetch_at);
    return {
      level: "inactive",
      lines: [
        { text: `No orbit data yet. Thrax will retry CelesTrak at ${retry} UTC.`, tone: "plain" },
      ],
    };
  }

  const epoch = utcDateAndMinute(current.epoch);
  const lines: BadgeLine[] = [
    {
      text: `Elements: CelesTrak · epoch ${epoch} UTC · ${current.age_hours.toFixed(1)} h old`,
      tone: "plain",
    },
  ];
  // One decimal without a trailing ".0", as the app flow writes it: "3.4 days", "8 days".
  const ageDays = Number((current.age_hours / 24).toFixed(1));
  if (current.staleness === "warning") {
    const text = `Elements ${ageDays} days old: predictions may be off by several seconds`;
    lines.push({ text, tone: "level" });
  }
  if (current.staleness === "alarm") {
    const text = `Elements ${ageDays} days old: don't plan passes on these predictions`;
    lines.push({ text, tone: "level" });
  }
  if (current.last_attempt?.outcome === "failure") {
    const at = utcMinute(current.last_attempt.at);
    lines.push({
      text: `Couldn't reach CelesTrak at ${at}, using cached elements`,
      tone: "warning",
    });
  }
  return { level: current.staleness, lines };
}
