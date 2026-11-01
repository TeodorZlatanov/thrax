import { describe, expect, it } from "vitest";

import {
  argumentHelp,
  argumentProblem,
  confirmationFor,
  formProblems,
  isRisky,
  riskyEffect,
  riskyName,
} from "./commandForm";
import type { CommandArgument, LibraryCommand } from "./commandingApi";

const MODE: CommandArgument = { name: "mode", kind: "enumeration", choices: ["NOMINAL", "SAFE"] };
const INTERVAL: CommandArgument = { name: "interval", kind: "integer", min: 1, max: 60, unit: "s" };

function command(name: string, overrides: Partial<LibraryCommand> = {}): LibraryCommand {
  return {
    name,
    qualifiedName: `/BALKAN2/${name}`,
    description: "",
    group: "TEST",
    arguments: [],
    risky: { kind: "never" },
    ...overrides,
  };
}

const SET_MODE = command("SET_MODE", {
  arguments: [MODE],
  risky: { kind: "when", argument: "mode", value: "SAFE" },
});
const HK_INTERVAL = command("HK_INTERVAL", { arguments: [INTERVAL] });
const FROM: CommandArgument = { name: "from", kind: "time" };
const TO: CommandArgument = { name: "to", kind: "time" };
const DUMP = command("DUMP", { arguments: [FROM, TO] });

describe("a Command's form", () => {
  it("gives an integer's unit and range as its helper text", () => {
    expect(argumentHelp(INTERVAL)).toBe("1 to 60 s");
    expect(argumentHelp(MODE)).toBeNull();
  });

  it("names the valid range for an integer out of it, empty, or not whole", () => {
    for (const value of ["0", "61", "", "2.5", "ten"]) {
      expect(argumentProblem(INTERVAL, value)).toBe("Enter a value from 1 to 60 s");
    }
    expect(argumentProblem(INTERVAL, "60")).toBeNull();
    expect(argumentProblem(INTERVAL, " 1 ")).toBeNull();
  });

  it("takes a decimal in its range, and names the range otherwise", () => {
    const latitude: CommandArgument = {
      name: "latitude",
      kind: "decimal",
      min: -90,
      max: 90,
      unit: "deg",
    };
    expect(argumentHelp(latitude)).toBe("-90 to 90 deg");
    for (const value of ["42.6977", "-90", " 0.5 "]) {
      expect(argumentProblem(latitude, value)).toBeNull();
    }
    for (const value of ["90.1", "", "north", "Infinity"]) {
      expect(argumentProblem(latitude, value)).toBe("Enter a value from -90 to 90 deg");
    }
  });

  it("asks for a Mode until one is chosen", () => {
    expect(argumentProblem(MODE, "")).toBe("Enter a Mode");
    expect(argumentProblem(MODE, "SAFE")).toBeNull();
  });

  it("lists every problem by argument, and none for a Command without arguments", () => {
    expect(formProblems(HK_INTERVAL, {})).toEqual({ interval: "Enter a value from 1 to 60 s" });
    expect(formProblems(command("PING"), {})).toEqual({});
  });
});

describe("risky Commands", () => {
  it("asks again for SET_MODE SAFE but not NOMINAL", () => {
    expect(isRisky(SET_MODE, { mode: "SAFE" })).toBe(true);
    expect(isRisky(SET_MODE, { mode: "NOMINAL" })).toBe(false);
    expect(isRisky(command("TX_OFF", { risky: { kind: "always" } }), {})).toBe(true);
    expect(isRisky(command("PING"), {})).toBe(false);
  });

  it("names the action and what follows, in the app flow's words", () => {
    expect(confirmationFor(SET_MODE, { mode: "SAFE" })).toEqual({
      title: "Switch BALKAN-2-SIM to safe mode?",
      body: "The platform draw drops to 6 W, Housekeeping comes down every 10 s and the Onboard Schedule stops. Only SET_MODE NOMINAL brings it back.",
      confirm: "Send SET_MODE SAFE",
    });
    expect(confirmationFor(command("TX_OFF", { risky: { kind: "always" } }), {})).toMatchObject({
      title: "Switch the transmitter off?",
      confirm: "Send TX OFF",
    });
    expect(confirmationFor(command("HK_OFF", { risky: { kind: "always" } }), {})).toMatchObject({
      title: "Switch Housekeeping off?",
      confirm: "Switch Housekeeping off",
    });
    expect(confirmationFor(command("CLEAR_STORE", { risky: { kind: "always" } }), {})).toEqual({
      title: "Clear the Onboard store?",
      body: "Every recorded packet not yet dumped is lost. This can't be undone.",
      confirm: "Clear Onboard store",
    });
    expect(
      confirmationFor(command("SET_ONBOARD_TIME", { risky: { kind: "always" } }), {}, "queue"),
    ).toEqual({
      title: "Set onboard time?",
      body: "BALKAN-2-SIM's clock jumps to the Sim Clock. Onboard Schedule entries run by the corrected time.",
      confirm: "Queue setting onboard time",
    });
    expect(confirmationFor(SET_MODE, { mode: "NOMINAL" })).toBeNull();
  });
});

describe("ADCS_MODE", () => {
  const ADCS_MODE = command("ADCS_MODE", {
    risky: { kind: "when", argument: "mode", value: "DETUMBLE" },
  });

  it("asks again for DETUMBLE, in the app flow's words, and not for SUN or NADIR", () => {
    expect(confirmationFor(ADCS_MODE, { mode: "DETUMBLE" })).toEqual({
      title: "Switch the ADCS to DETUMBLE?",
      body: "BALKAN-2-SIM stops pointing while its magnetorquers slow it down. Solar input falls until it is back in SUN.",
      confirm: "Send ADCS_MODE DETUMBLE",
    });
    expect(confirmationFor(ADCS_MODE, { mode: "SUN" })).toBeNull();
    expect(confirmationFor(ADCS_MODE, { mode: "NADIR" })).toBeNull();
  });

  it("names the button for queueing and scheduling DETUMBLE", () => {
    expect(confirmationFor(ADCS_MODE, { mode: "DETUMBLE" }, "queue")?.confirm).toBe(
      "Queue ADCS_MODE DETUMBLE",
    );
    expect(confirmationFor(ADCS_MODE, { mode: "DETUMBLE" }, "schedule")?.confirm).toBe(
      "Schedule ADCS_MODE DETUMBLE",
    );
    expect(riskyName(ADCS_MODE, { mode: "DETUMBLE" })).toBe("ADCS_MODE DETUMBLE");
  });
});

describe("HEATER", () => {
  const HEATER = command("HEATER", { risky: { kind: "when", argument: "mode", value: "OFF" } });

  it("asks again for OFF, in the app flow's words, and not for AUTO", () => {
    expect(confirmationFor(HEATER, { mode: "OFF" })).toEqual({
      title: "Switch the battery heater off?",
      body: "Nothing keeps the battery warm in eclipse. Below 0 °C it can be damaged.",
      confirm: "Switch heater off",
    });
    expect(confirmationFor(HEATER, { mode: "AUTO" })).toBeNull();
  });

  it("names the button for queueing and scheduling OFF", () => {
    expect(confirmationFor(HEATER, { mode: "OFF" }, "queue")?.confirm).toBe("Queue heater off");
    expect(confirmationFor(HEATER, { mode: "OFF" }, "schedule")?.confirm).toBe(
      "Schedule heater off",
    );
    expect(riskyName(HEATER, { mode: "OFF" })).toBe("HEATER OFF");
    expect(riskyEffect(HEATER, { mode: "OFF" })).toBe("Nothing keeps the battery warm");
  });
});

describe("risky Commands when queued", () => {
  it("names the button for queueing, and says in a few words what each will do", () => {
    const txOff = command("TX_OFF", { risky: { kind: "always" } });

    expect(confirmationFor(txOff, {}, "queue")?.confirm).toBe("Queue TX OFF");
    expect(confirmationFor(SET_MODE, { mode: "SAFE" }, "queue")?.confirm).toBe(
      "Queue SET_MODE SAFE",
    );
    expect(riskyEffect(txOff, {})).toBe("No Telemetry until TX ON");
  });

  it("names the button for storing one in the Onboard Schedule", () => {
    const txOff = command("TX_OFF", { risky: { kind: "always" } });

    expect(confirmationFor(txOff, {}, "schedule")).toMatchObject({
      title: "Switch the transmitter off?",
      confirm: "Schedule TX OFF",
    });
    expect(
      confirmationFor(command("ODD", { risky: { kind: "always" } }), {}, "schedule")?.confirm,
    ).toBe("Schedule ODD");
  });
});

describe("a time argument", () => {
  it("says how to write the time, as the Telemetry plot shows it", () => {
    expect(argumentHelp(FROM)).toBe("As on the Telemetry plot, such as 2026-10-30 03:00:00");
  });

  it("refuses an empty or malformed time", () => {
    expect(argumentProblem(FROM, "")).toBe("Enter a time as 2026-10-30 03:00:00");
    expect(argumentProblem(FROM, "03:00")).toBe("Enter a time as 2026-10-30 03:00:00");
    expect(argumentProblem(FROM, "2026-10-30 03:00:00")).toBeNull();
  });

  it("refuses a span that ends before it starts, under its To field", () => {
    expect(formProblems(DUMP, { from: "2026-10-30 09:30:00", to: "2026-10-30 03:00:00" })).toEqual({
      to: "Enter a time after From",
    });
    expect(formProblems(DUMP, { from: "2026-10-30 03:00:00", to: "2026-10-30 03:00:00" })).toEqual(
      {},
    );
  });

  it("names a malformed To before the span", () => {
    expect(formProblems(DUMP, { from: "2026-10-30 09:30:00", to: "soon" })).toEqual({
      to: "Enter a time as 2026-10-30 03:00:00",
    });
  });
});
