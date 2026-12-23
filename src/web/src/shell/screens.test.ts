import { describe, expect, it } from "vitest";

import { SCREEN_PATHS, screenForPath } from "./screens";

describe("screen addresses", () => {
  it("maps each screen's path back to it", () => {
    expect(screenForPath(SCREEN_PATHS["mission-overview"])).toBe("mission-overview");
    expect(screenForPath(SCREEN_PATHS["orbit-tracking"])).toBe("orbit-tracking");
    expect(screenForPath(SCREEN_PATHS.telemetry)).toBe("telemetry");
    expect(screenForPath(SCREEN_PATHS.subsystems)).toBe("subsystems");
    expect(screenForPath(SCREEN_PATHS["ground-stations"])).toBe("ground-stations");
    expect(screenForPath(SCREEN_PATHS["pass-scheduler"])).toBe("pass-scheduler");
    expect(screenForPath(SCREEN_PATHS.commanding)).toBe("commanding");
    expect(screenForPath(SCREEN_PATHS["onboard-schedule"])).toBe("onboard-schedule");
    expect(screenForPath(SCREEN_PATHS.logbook)).toBe("logbook");
    expect(screenForPath(SCREEN_PATHS.instructor)).toBe("instructor");
    expect(screenForPath(SCREEN_PATHS.accounts)).toBe("accounts");
    expect(screenForPath(SCREEN_PATHS["your-account"])).toBe("your-account");
  });

  it("ignores a trailing slash", () => {
    expect(screenForPath("/telemetry/")).toBe("telemetry");
  });

  it("opens Mission Overview at the root and for an unknown path", () => {
    expect(screenForPath("/")).toBe("mission-overview");
    expect(screenForPath("/nowhere")).toBe("mission-overview");
    expect(screenForPath("/orbit-tracking")).toBe("orbit-tracking");
  });
});
