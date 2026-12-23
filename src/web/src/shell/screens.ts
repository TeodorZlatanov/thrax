import { useCallback, useEffect, useState } from "react";

/** The screens: those the rail leads to, in rail order, then those off the rail. */
export type Screen =
  | "mission-overview"
  | "orbit-tracking"
  | "attitude"
  | "telemetry"
  | "subsystems"
  | "ground-stations"
  | "pass-scheduler"
  | "commanding"
  | "onboard-schedule"
  | "procedures"
  | "alarms"
  | "logbook"
  | "anomalies"
  | "debriefs"
  | "payload"
  | "replay"
  | "spacecraft"
  | "instructor"
  | "accounts"
  | "your-account";

/** Each screen's address, so a reload or a shared link opens the same screen. */
export const SCREEN_PATHS: Record<Screen, string> = {
  "mission-overview": "/",
  "orbit-tracking": "/orbit-tracking",
  attitude: "/attitude",
  telemetry: "/telemetry",
  subsystems: "/subsystems",
  "ground-stations": "/ground-stations",
  "pass-scheduler": "/pass-scheduler",
  commanding: "/commanding",
  "onboard-schedule": "/onboard-schedule",
  procedures: "/procedures",
  alarms: "/alarms",
  logbook: "/logbook",
  anomalies: "/anomalies",
  debriefs: "/debriefs",
  payload: "/payload",
  replay: "/replay",
  spacecraft: "/spacecraft",
  instructor: "/instructor",
  accounts: "/accounts",
  "your-account": "/your-account",
};

/** The screen for an address; anything unknown opens Mission Overview, where a shift starts. */
export function screenForPath(path: string): Screen {
  const trimmed = path.length > 1 ? path.replace(/\/+$/, "") : path;
  const found = Object.entries(SCREEN_PATHS).find(([, screenPath]) => screenPath === trimmed);
  return (found?.[0] as Screen | undefined) ?? "mission-overview";
}

/** The screen shown now, and a way to open another one that Back and Forward understand. */
export function useScreen(): [Screen, (screen: Screen) => void] {
  const [screen, setScreen] = useState(() => screenForPath(window.location.pathname));

  useEffect(() => {
    const follow = () => setScreen(screenForPath(window.location.pathname));
    window.addEventListener("popstate", follow);
    return () => window.removeEventListener("popstate", follow);
  }, []);

  const open = useCallback((next: Screen) => {
    if (screenForPath(window.location.pathname) !== next) {
      window.history.pushState(null, "", SCREEN_PATHS[next]);
    }
    setScreen(next);
  }, []);
  return [screen, open];
}
