import { describe, expect, it } from "vitest";

import type { HistoryRow } from "../commanding/commandingView";
import type { TelemetryView } from "../telemetry/telemetryView";
import type { TelemetrySnapshot } from "../telemetry/yamcsApi";
import {
  type AdcsMode,
  decidePicture,
  followTurn,
  imageExpected,
  knownPlace,
  noticeImage,
  type PictureInputs,
  stopPicture,
  type TurnProgress,
  turnToGo,
} from "./decidePicture";
import type { Moment, SpacecraftShape } from "./pictureApi";
import type { Quaternion } from "./rotation";

const NOW = Date.parse("2026-12-21T09:44:00Z");
const MINUTE = 60_000;

const ROOT = Math.SQRT1_2;
/** The body lying along TEME's axes: the arrays at +Y, the imager down -Z. */
const LEVEL: Quaternion = [1, 0, 0, 0];
/** Turned about X, the imager's axis with it. */
const aboutX = (degrees: number): Quaternion => {
  const half = (degrees * Math.PI) / 360;
  return [Math.cos(half), Math.sin(half), 0, 0];
};
/** Turned about Z, the imager's own axis, which leaves the imager where it looked. */
const aboutZ = (degrees: number): Quaternion => {
  const half = (degrees * Math.PI) / 360;
  return [Math.cos(half), 0, 0, Math.sin(half)];
};

const SHAPE: SpacecraftShape = {
  model: "6U",
  sizeMm: [100, 226.3, 340.5],
  wingWidthMm: 226.3,
  wingLengthMm: 340.5,
  solarGenerationW: 38.4,
  hasImager: true,
};

/** The Sun along +Y: SUN and a level NADIR ask for much the same, and the track is a quarter off. */
const MOMENT: Moment = {
  atMs: NOW,
  positionKm: [0, 0, 6880],
  velocityKmPerS: [7.6, 0, 0],
  sunDirection: [0, 1, 0],
  inEclipse: false,
  earthRotationDeg: 0,
  latitudeDeg: 42,
  longitudeDeg: 25,
  attitudes: {
    sun: aboutX(90),
    nadir: LEVEL,
    nadirAlongTrack: [ROOT, 0, 0, ROOT],
    target: null,
  },
};

function snapshot(
  mode: AdcsMode,
  [w, x, y, z]: Quaternion,
  more: Record<string, string | number> = {},
): TelemetrySnapshot {
  const values = {
    ADCS_MODE: mode,
    ATT_QW: w,
    ATT_QX: x,
    ATT_QY: y,
    ATT_QZ: z,
    RATE_X: 0.3,
    RATE_Y: 0.4,
    RATE_Z: 0,
    SA_P: 28.2,
    SCHEDULE_STATE: "ENABLED",
    IMAGER_STATE: "IDLE",
    SBAND_TX: "OFF",
    ...more,
  };
  return Object.fromEntries(
    Object.entries(values).map(([name, value]) => [
      name,
      { value, generationMs: NOW, limit: "none" as const },
    ]),
  ) as TelemetrySnapshot;
}

function telemetry(
  values: TelemetrySnapshot,
  how: Partial<Extract<TelemetryView, { kind: "values" }>> = {},
): TelemetryView {
  return {
    kind: "values",
    snapshot: values,
    packetMs: NOW,
    receiving: true,
    late: false,
    paused: false,
    headline: "",
    transmitterOff: false,
    ...how,
  };
}

function row(
  command: string,
  values: Record<string, string>,
  how: Partial<HistoryRow> = {},
): HistoryRow {
  return {
    id: `${command}-${how.sentMs ?? NOW}`,
    command,
    arguments: "",
    values,
    sentAt: "",
    sentMs: NOW - MINUTE,
    stage: "COMPLETED",
    message: "",
    sequenceCount: 1,
    steps: [],
    runAtMs: null,
    run: null,
    automatic: false,
    by: null,
    ...how,
  };
}

const SOFIA = { latitude: "42.7", longitude: "23.32" };

const SOFIA_PLACE = { latitudeDeg: 42.7, longitudeDeg: 23.32 };

/** The picture of a spacecraft settled in NADIR, with Flight Dynamics aimed at Sofia. */
function picture(how: Partial<PictureInputs> = {}) {
  const moment = how.moment === undefined ? MOMENT : how.moment;
  return decidePicture({
    telemetry: telemetry(snapshot("NADIR", LEVEL)),
    station: "PLANA",
    next: "Next AOS SVALBARD in 0:20:00",
    shape: SHAPE,
    moment,
    packetMoment: moment,
    positionHeld: false,
    sunDirection: MOMENT.sunDirection,
    targetPlace: SOFIA_PLACE,
    offset: null,
    history: [],
    chosen: null,
    chosenTarget: { kind: "below" },
    progress: null,
    lastImageAtMs: null,
    nowMs: NOW,
    sampledMs: how.nowMs ?? NOW,
    ...how,
  });
}

/** One look at a spacecraft, `atS` seconds after the first. */
type Look = { atS: number; how: Partial<PictureInputs>; packetAtS?: number };

/** Follow a spacecraft from look to look, as the view does, and give what each one says. */
function follow(looks: readonly Look[]) {
  let progress: TurnProgress | null = null;
  return looks.map(({ atS, how, packetAtS = atS }) => {
    const heard = how.telemetry ?? telemetry(snapshot("NADIR", LEVEL));
    const inputs = {
      ...LOOKING,
      ...how,
      nowMs: NOW + atS * 1000,
      sampledMs: NOW + packetAtS * 1000,
      telemetry: { ...heard, packetMs: NOW + packetAtS * 1000 } as TelemetryView,
    };
    const turn = turnToGo(inputs);
    progress = turn && followTurn(progress, turn);
    return picture({ ...inputs, progress });
  });
}

/** What a look at the turn needs, for a spacecraft with nothing asked of it. */
const LOOKING = {
  moment: MOMENT,
  packetMoment: MOMENT,
  positionHeld: false,
  sunDirection: MOMENT.sunDirection,
  targetPlace: SOFIA_PLACE,
  offset: null,
  history: [],
  lastImageAtMs: null,
  nowMs: NOW,
  sampledMs: NOW,
};

const chosen = (name: string, values: Record<string, string> = {}, valid = true) => ({
  chosen: { name, values, valid },
});

describe("measured or expected", () => {
  it("is measured, as the newest packet says, while Telemetry arrives", () => {
    const shown = picture({ telemetry: telemetry(snapshot("SUN", aboutX(70))) });

    expect(shown.spacecraft).toEqual({ kind: "measured", attitude: aboutX(70) });
    expect(shown.source).toBe("Telemetry through PLANA");
  });

  it.each([{ receiving: false }, { paused: true }, { receiving: false, transmitterOff: true }])(
    "is expected whenever S3 greys its values: %o",
    (how) => {
      const shown = picture({ telemetry: telemetry(snapshot("SUN", aboutX(70)), how) });

      expect(shown.spacecraft).toEqual({ kind: "expected", attitude: MOMENT.attitudes.sun });
      expect(shown.source).toBe("Last Telemetry 09:44:00 UTC");
      expect(shown.headline).toBe("In SUN, as last heard");
      expect(shown.rateDegS).toBeNull();
      expect(shown.detail).toBe("About 0 W expected · Next AOS SVALBARD in 0:20:00");
    },
  );

  it("stays measured when a packet is only late", () => {
    expect(
      picture({ telemetry: telemetry(snapshot("SUN", LEVEL), { late: true }) }).spacecraft.kind,
    ).toBe("measured");
  });

  it("says so when it was last heard in DETUMBLE, and keeps its last attitude", () => {
    const shown = picture({
      telemetry: telemetry(snapshot("DETUMBLE", aboutX(33), { RATE_X: 1.2, RATE_Y: 1.6 }), {
        receiving: false,
      }),
    });

    expect(shown.spacecraft.kind).toBe("unknown");
    expect(shown.spacecraft).toHaveProperty(
      "attitude",
      aboutX(33).map((part) => expect.closeTo(part)),
    );
    expect(shown.headline).toBe("Where it points now isn't known");
    expect(shown.rateDegS).toBeNull();
    expect(shown.generatedW).toBeNull();
    expect(shown.detail).toContain("It was turning at 2.0 °/s when last heard");
  });

  it("says so for TARGET at a place the history doesn't give", () => {
    const heard = telemetry(snapshot("TARGET", LEVEL), { receiving: false });

    expect(picture({ telemetry: heard }).spacecraft.kind).toBe("unknown");
    expect(
      picture({ telemetry: heard, history: [row("ADCS_TARGET", SOFIA)] }).spacecraft.kind,
    ).toBe("expected");
  });

  it("draws no spacecraft before any Telemetry has come down", () => {
    const shown = picture({ telemetry: { kind: "no-telemetry", nextAos: null } });

    expect(shown.spacecraft.kind).toBe("none");
    expect([shown.headline, shown.detail]).toEqual([
      "No Telemetry yet",
      "Next AOS SVALBARD in 0:20:00",
    ]);
  });

  it("takes a packet from before there was an attitude for none", () => {
    expect(picture({ telemetry: telemetry(snapshot("SUN", [0, 0, 0, 0])) }).spacecraft.kind).toBe(
      "none",
    );
  });

  it("shows a measured spacecraft without an orbit, and nothing it would have to guess", () => {
    const shown = picture({ moment: null, ...chosen("ADCS_MODE", { mode: "SUN" }) });

    expect(shown.spacecraft.kind).toBe("measured");
    expect(shown.sunAngleDeg).toBeCloseTo(0);
    expect(shown.dashed).toBeNull();
  });
});

describe("the chosen Command", () => {
  it.each([
    ["ADCS_MODE", { mode: "SUN" }, MOMENT.attitudes.sun],
    ["SET_MODE", { mode: "SAFE" }, MOMENT.attitudes.sun],
    ["IMG_CAPTURE", { bands: "PAN" }, MOMENT.attitudes.nadirAlongTrack],
  ])("%s %o draws where it would turn", (name, values, attitude) => {
    expect(picture(chosen(name, values)).dashed).toEqual({ kind: "preview", attitude });
  });

  it("NADIR draws its attitude from SUN", () => {
    const shown = picture({
      telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun)),
      ...chosen("ADCS_MODE", { mode: "NADIR" }),
    });

    expect(shown.dashed).toEqual({ kind: "preview", attitude: LEVEL });
    expect(shown.chosenNote).toBeNull();
  });

  it("works between Passes too, against the expected attitude", () => {
    const shown = picture({
      telemetry: telemetry(snapshot("NADIR", aboutX(12)), { receiving: false }),
      ...chosen("ADCS_MODE", { mode: "SUN" }),
    });

    expect(shown.spacecraft.kind).toBe("expected");
    expect(shown.dashed).toEqual({ kind: "preview", attitude: MOMENT.attitudes.sun });
  });

  it("aims at a place in view, and says when it is below the horizon", () => {
    const at = aboutX(40);
    const inView = picture({
      ...chosen("ADCS_TARGET", SOFIA),
      chosenTarget: { kind: "up", attitude: at },
    });
    const below = picture({
      telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun)),
      ...chosen("ADCS_TARGET", SOFIA),
    });

    expect(inView.dashed).toEqual({ kind: "preview", attitude: at });
    expect(below.dashed).toEqual({ kind: "preview", attitude: LEVEL });
    expect(below.chosenNote).toBe(
      "That place is below the horizon. TARGET holds NADIR until it rises.",
    );
  });

  it("claims nothing of a place Flight Dynamics hasn't placed yet", () => {
    const shown = picture({ ...chosen("ADCS_TARGET", SOFIA), chosenTarget: { kind: "unknown" } });

    expect(shown.dashed).toBeNull();
    expect(shown.chosenNote).toBe("Waiting for Flight Dynamics to place it.");
  });

  it.each([{ positionHeld: true }, { moment: null }])(
    "says it can't tell where NADIR would point without a position: %o",
    (how) => {
      const shown = picture({
        telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun)),
        ...how,
        ...chosen("ADCS_MODE", { mode: "NADIR" }),
      });

      expect(shown.dashed).toBeNull();
      expect(shown.chosenNote).toBe("Where that would turn it isn't known without its position.");
    },
  );

  it.each([
    ["PING", {}, "PING doesn't turn the spacecraft."],
    ["SET_MODE", { mode: "NOMINAL" }, "SET_MODE doesn't turn the spacecraft."],
    [
      "ADCS_MODE",
      { mode: "DETUMBLE" },
      "DETUMBLE stops pointing, so there is no attitude to show.",
    ],
  ])("%s %o draws nothing and says why", (name, values, note) => {
    const shown = picture(chosen(name, values));

    expect(shown.dashed).toBeNull();
    expect(shown.chosenNote).toBe(note);
  });

  it("IMG_CAPTURE turns the spacecraft only from NADIR", () => {
    const sun = { telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun)) };

    expect(picture(chosen("IMG_CAPTURE", { bands: "PAN" })).chosenNote).toBe(
      "In NADIR this first turns the spacecraft along its track.",
    );
    expect(picture({ ...sun, ...chosen("IMG_CAPTURE", { bands: "PAN" }) }).chosenNote).toBe(
      "IMG_CAPTURE doesn't turn the spacecraft.",
    );
  });

  it("draws and says nothing while an argument is missing or out of range", () => {
    const shown = picture(chosen("ADCS_TARGET", { latitude: "91", longitude: "0" }, false));

    expect([shown.dashed, shown.chosenNote]).toEqual([null, null]);
  });

  it("draws nothing when the spacecraft is already there", () => {
    const shown = picture(chosen("ADCS_MODE", { mode: "NADIR" }));

    expect(shown.dashed).toBeNull();
    expect(shown.chosenNote).toBe("The spacecraft already points that way.");
    const between = picture({
      telemetry: telemetry(snapshot("NADIR", LEVEL), { receiving: false }),
      ...chosen("ADCS_MODE", { mode: "NADIR" }),
    });
    expect(between.chosenNote).toBe("The spacecraft should already point that way.");
  });
});

describe("a turn under way", () => {
  const turning = (toGoDeg: number, how: Partial<PictureInputs> = {}) =>
    picture({ telemetry: telemetry(snapshot("SUN", aboutX(90 - toGoDeg))), ...how });

  it("reads Commanded once the packet says the new mode, until it is within 2.5°", () => {
    const sent = chosen("ADCS_MODE", { mode: "SUN" });

    expect(turning(48, sent).dashed).toEqual({
      kind: "commanded",
      attitude: MOMENT.attitudes.sun,
    });
    expect(turning(2, sent).dashed).toBeNull();
  });

  it("counts the whole turn down, with the rate and the power", () => {
    const shown = turning(48);

    expect(shown.headline).toBe("Turning to the Sun");
    expect(shown.detail).toBe("48° to go at 0.50 °/s · 28 W from the arrays");
  });

  it("is on its target once it is there", () => {
    expect(turning(1).headline).toBe("Arrays on the Sun");
    expect(picture().headline).toBe("Imager on the Earth below");
  });

  it("says a spacecraft no nearer for 30 s is off its mode, and never why", () => {
    const stuck: TurnProgress = { goal: "NADIR", nearestDeg: 12, atMs: NOW - 31_000 };
    const shown = picture({
      telemetry: telemetry(snapshot("NADIR", aboutX(12), { RW_X: 0 })),
      progress: stuck,
    });

    expect(shown.headline).toBe("Off NADIR by 12°");
    expect(shown.toGoDeg).toBeNull();
    expect(`${shown.headline} ${shown.detail}`).not.toMatch(/wheel|seiz|fault/i);
  });

  it("never reads a lag about the imager's axis as off NADIR, as when the Sun is overhead", () => {
    const lagging: TurnProgress = { goal: "NADIR", nearestDeg: 60, atMs: NOW - 5 * MINUTE };

    expect(
      picture({ telemetry: telemetry(snapshot("NADIR", aboutZ(170))), progress: lagging }).headline,
    ).toBe("Imager on the Earth below");
  });

  it("keeps the nearest it has come, and starts again with a new goal", () => {
    const first = followTurn(null, { goal: "SUN", toGoDeg: 90, packetMs: 0 });
    const nearer = followTurn(first, { goal: "SUN", toGoDeg: 60, packetMs: 1000 });
    const back = followTurn(nearer, { goal: "SUN", toGoDeg: 61, packetMs: 2000 });
    const other = followTurn(back, { goal: "NADIR", toGoDeg: 80, packetMs: 3000 });

    expect(nearer).toEqual({ goal: "SUN", nearestDeg: 60, atMs: 1000 });
    expect(back).toBe(nearer);
    expect(other.nearestDeg).toBe(80);
  });

  it("measures the turn only from live Telemetry", () => {
    const heard = snapshot("SUN", aboutX(40));
    const from = (how: { receiving: boolean }) =>
      turnToGo({ ...LOOKING, telemetry: telemetry(heard, how) });

    expect(from({ receiving: true })?.toGoDeg).toBeCloseTo(50);
    expect(from({ receiving: false })).toBeNull();
  });

  it("turns for an Image asked for long after it settled", () => {
    const history = [row("IMG_CAPTURE", { bands: "PAN" }, { sentMs: NOW + 40_000 })];
    const at = (degrees: number) => telemetry(snapshot("NADIR", aboutZ(degrees)));

    const said = follow([
      { atS: 0, how: { telemetry: at(0) } },
      { atS: 40, how: { telemetry: at(0) } },
      { atS: 41, how: { telemetry: at(0), history } },
      { atS: 60, how: { telemetry: at(19), history } },
    ]);

    expect(said.map(({ headline }) => headline)).toEqual([
      "Imager on the Earth below",
      "Imager on the Earth below",
      "Turning for an Image",
      "Turning for an Image",
    ]);
    expect(said[3].detail).toContain("71° to go");
  });

  it("turns to another place, or to one that has just risen, long after it settled", () => {
    const near = { ...MOMENT, attitudes: { ...MOMENT.attitudes, target: LEVEL } };
    const far = { ...MOMENT, attitudes: { ...MOMENT.attitudes, target: aboutX(60) } };
    const PLOVDIV = { latitudeDeg: 42.1, longitudeDeg: 24.7 };
    const held = { telemetry: telemetry(snapshot("TARGET", LEVEL)) };
    const first = [row("ADCS_TARGET", SOFIA)];
    const second = [
      row("ADCS_TARGET", { latitude: "42.1", longitude: "24.7" }, { sentMs: NOW }),
      ...first,
    ];
    const aimedAt = (moment: Moment, history: HistoryRow[], targetPlace = SOFIA_PLACE) => ({
      ...held,
      moment,
      packetMoment: moment,
      history,
      targetPlace,
    });

    const moved = follow([
      { atS: 0, how: aimedAt(near, first) },
      { atS: 40, how: aimedAt(near, first) },
      { atS: 41, how: aimedAt(far, second, PLOVDIV) },
    ]);
    const risen = follow([
      { atS: 0, how: aimedAt(MOMENT, first) },
      { atS: 40, how: aimedAt(MOMENT, first) },
      { atS: 41, how: aimedAt(far, first) },
    ]);

    expect(moved[2].headline).toBe("Turning to 42.10° N 24.70° E");
    expect(risen[2].headline).toBe("Turning to 42.70° N 23.32° E");
  });

  it("isn't off its mode between two packets a minute apart, and is when the next is no nearer", () => {
    const at = (toGoDeg: number) => telemetry(snapshot("SUN", aboutX(90 - toGoDeg)));

    const said = follow([
      { atS: 0, packetAtS: 0, how: { telemetry: at(90) } },
      { atS: 59, packetAtS: 0, how: { telemetry: at(90) } },
      { atS: 60, packetAtS: 60, how: { telemetry: at(45) } },
      { atS: 119, packetAtS: 60, how: { telemetry: at(45) } },
      { atS: 120, packetAtS: 120, how: { telemetry: at(45) } },
    ]).map(({ headline }) => headline);

    expect(said.slice(0, 4)).toEqual(Array(4).fill("Turning to the Sun"));
    expect(said[4]).toBe("Off SUN by 45°");
  });

  it("judges a packet by where its mode asked it to point when it was sampled", () => {
    const now = { ...MOMENT, attitudes: { ...MOMENT.attitudes, nadir: aboutX(4) } };

    const shown = picture({ moment: now, packetMoment: MOMENT });

    expect(shown.headline).toBe("Imager on the Earth below");
    expect(shown.dashed).toBeNull();
  });

  it("judges a packet by the Commands that had run when it was sampled", () => {
    const history = [row("IMG_CAPTURE", { bands: "PAN" }, { sentMs: NOW - 3000 })];
    const packet = { telemetry: telemetry(snapshot("NADIR", LEVEL)), history };

    const before = picture({ ...packet, sampledMs: NOW - 10_000 });
    const after = picture({ ...packet, sampledMs: NOW });

    // The turn is asked for by now, but this packet couldn't have begun it.
    expect(before.headline).toBe("Imager on the Earth below");
    expect(before.dashed?.kind).toBe("commanded");
    expect(after.headline).toBe("Turning for an Image");
  });

  it("isn't on a place that rose since the packet was sampled", () => {
    const risen = { ...MOMENT, attitudes: { ...MOMENT.attitudes, target: aboutX(60) } };

    const shown = picture({
      telemetry: telemetry(snapshot("TARGET", LEVEL)),
      history: [row("ADCS_TARGET", SOFIA)],
      moment: risen,
      packetMoment: MOMENT,
    });

    expect(shown.headline).toBe("Imager on the Earth below");
    expect(shown.dashed?.kind).toBe("commanded");
  });
});

describe("while the position is stopped", () => {
  const stoppedAt = picture({ telemetry: telemetry(snapshot("NADIR", LEVEL)) });

  it("keeps the measured spacecraft where it was over the Earth it was over", () => {
    const now = picture({
      telemetry: telemetry(snapshot("NADIR", aboutX(12))),
      positionHeld: true,
    });

    expect(stopPicture(stoppedAt, now).spacecraft).toEqual({ kind: "measured", attitude: LEVEL });
  });

  it("still turns to a hologram at LOS, and draws what the form asks now", () => {
    const heard = telemetry(snapshot("NADIR", aboutX(12)), { receiving: false });
    const now = picture({
      telemetry: heard,
      positionHeld: true,
      ...chosen("ADCS_MODE", { mode: "SUN" }),
    });

    const stopped = stopPicture(stoppedAt, now);

    expect(stopped.spacecraft.kind).toBe("expected");
    expect(stopped.dashed?.kind).toBe("preview");
  });

  it("doesn't call it eclipse by where the spacecraft was a while ago", () => {
    const shown = picture({
      moment: { ...MOMENT, inEclipse: true },
      telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun, { SA_P: 38 })),
      positionHeld: true,
    });

    expect(shown.headline).toBe("Arrays on the Sun");
    expect(shown.detail).toBe("38 W from the arrays");
  });
});

describe("when where it should point isn't known", () => {
  it("holds nothing against a spacecraft while Flight Dynamics is silent", () => {
    const shown = picture({
      telemetry: telemetry(snapshot("NADIR", aboutX(12), { POINT_ERR: 0.13 })),
      positionHeld: true,
      progress: { goal: "NADIR", nearestDeg: 0.1, atMs: NOW - 5 * MINUTE },
    });

    expect(shown.headline).toBe("In NADIR");
    expect(shown.detail).toBe("Pointing error 0.13° · 28 W from the arrays");
    expect(shown.dashed).toBeNull();
  });

  it("doesn't call a TARGET without a known place settled", () => {
    const shown = picture({ telemetry: telemetry(snapshot("TARGET", LEVEL, { POINT_ERR: 30 })) });

    expect(shown.headline).toBe("In TARGET");
    expect(shown.detail).toBe("Pointing error 30.00° · 28 W from the arrays");
  });

  it("doesn't take Flight Dynamics' answer about another place for this one", () => {
    const shown = picture({
      telemetry: telemetry(snapshot("TARGET", LEVEL)),
      history: [row("ADCS_TARGET", SOFIA)],
      targetPlace: { latitudeDeg: 1, longitudeDeg: 2 },
    });

    expect(shown.headline).toBe("In TARGET");
  });

  it("still knows the way to the Sun without an orbit", () => {
    const at = (degrees: number) =>
      picture({ moment: null, telemetry: telemetry(snapshot("SUN", aboutX(degrees))) });

    expect(at(0).headline).toBe("Arrays on the Sun");
    expect(at(90).headline).toBe("Turning to the Sun");
    expect(at(90).detail).toContain("90° to go");
  });

  it("gives an attitude nobody knows no angle to the Sun", () => {
    const lost = telemetry(snapshot("DETUMBLE", aboutX(33)), { receiving: false });

    expect(picture({ telemetry: lost }).sunAngleDeg).toBeNull();
  });
});

describe("TARGET while its place is below the horizon", () => {
  const waiting = { history: [row("ADCS_TARGET", SOFIA)] };

  it("holds NADIR, and says why the imager isn't on the place", () => {
    const shown = picture({ ...waiting, telemetry: telemetry(snapshot("TARGET", LEVEL)) });

    expect(shown.headline).toBe("Imager on the Earth below");
    expect(shown.detail).toBe("42.70° N 23.32° E is below the horizon · 28 W from the arrays");
  });

  it("never reads a lag about the imager's axis as a fault, as in NADIR", () => {
    const shown = picture({
      ...waiting,
      telemetry: telemetry(snapshot("TARGET", aboutZ(170))),
      progress: { goal: "NADIR", nearestDeg: 60, atMs: NOW - 5 * MINUTE },
    });

    expect(shown.headline).toBe("Imager on the Earth below");
  });
});

describe("the rest of what it is doing", () => {
  it("names a tumble, and gives it no attitude to reach", () => {
    const shown = picture({ telemetry: telemetry(snapshot("DETUMBLE", aboutX(5))) });

    expect(shown.headline).toBe("Tumbling. The magnetorquers are slowing it");
    expect(shown.dashed).toBeNull();
  });

  it("holds SUN through an eclipse without an angle to the Sun", () => {
    const shown = picture({
      moment: { ...MOMENT, inEclipse: true },
      telemetry: telemetry(snapshot("SUN", MOMENT.attitudes.sun, { SA_P: 0 })),
    });

    expect(shown.headline).toBe("In eclipse, holding SUN");
    expect(shown.sunAngleDeg).toBeNull();
  });

  it("turns for an Image, then takes it", () => {
    const history = [row("IMG_CAPTURE", { bands: "PAN" })];
    const capturing = snapshot("NADIR", aboutZ(90), { IMAGER_STATE: "CAPTURING" });

    expect(picture({ history }).headline).toBe("Turning for an Image");
    expect(picture({ history }).dashed?.kind).toBe("commanded");
    expect(picture({ history, telemetry: telemetry(capturing) }).headline).toBe("Taking an Image");
  });

  it("goes back to following the Sun once the Image is seen taken", () => {
    const history = [row("IMG_CAPTURE", { bands: "PAN" })];
    const none = { files: null, lastImageAtMs: null };
    const before = noticeImage(none, snapshot("NADIR", LEVEL, { PAYLOAD_FILES: 1 }), NOW - 20_000);
    const after = noticeImage(before, snapshot("NADIR", LEVEL, { PAYLOAD_FILES: 2 }), NOW - 10_000);

    expect(before.lastImageAtMs).toBeNull();
    expect(after.lastImageAtMs).toBe(NOW - 10_000);
    expect(picture({ history, lastImageAtMs: after.lastImageAtMs }).headline).toBe(
      "Imager on the Earth below",
    );
  });

  it("names TARGET's place", () => {
    const at = aboutX(20);
    const shown = picture({
      moment: { ...MOMENT, attitudes: { ...MOMENT.attitudes, target: at } },
      history: [row("ADCS_TARGET", SOFIA)],
      telemetry: telemetry(snapshot("TARGET", at)),
    });

    expect(shown.headline).toBe("Imager on 42.70° N 23.32° E");
  });

  it("shows the S-band beam only while Telemetry says its transmitter is on", () => {
    const on = snapshot("NADIR", LEVEL, { SBAND_TX: "ON" });

    expect(picture({ telemetry: telemetry(on) }).sbandOn).toBe(true);
    expect(picture({ telemetry: telemetry(on, { receiving: false }) }).sbandOn).toBe(false);
  });
});

describe("what the ground knows of the Commands sent", () => {
  const FAST = { offsetS: 52, measuredAtMs: NOW };
  const tagged = (runAtMs: number, run: string | null) =>
    row(
      "ADCS_TARGET",
      { latitude: "10", longitude: "20" },
      { runAtMs, run, sentMs: NOW - 90 * MINUTE },
    );

  it("takes the newest ADCS_TARGET that ran", () => {
    const history = [
      row("ADCS_TARGET", { latitude: "1", longitude: "2" }, { stage: "FAILED" }),
      tagged(NOW - 2 * MINUTE, "Ran 09:42:00.1 onboard · COMPLETED"),
      row("ADCS_TARGET", SOFIA, { sentMs: NOW - 10 * MINUTE }),
    ];

    expect(knownPlace(history, null, NOW)).toEqual({ latitudeDeg: 10, longitudeDeg: 20 });
  });

  it("knows no place once a later one came due unheard", () => {
    const history = [
      tagged(NOW - MINUTE, null),
      row("ADCS_TARGET", SOFIA, { sentMs: NOW - 10 * MINUTE }),
    ];

    expect(knownPlace(history, null, NOW)).toBeNull();
    expect(knownPlace(history, null, NOW - 2 * MINUTE)).toEqual(SOFIA_PLACE);
  });

  it("still knows the place when the later one was taken off the Onboard Schedule", () => {
    const deletion = row(
      "SCHEDULE_DELETE",
      { entry_apid: "100", entry_sequence_count: "1" },
      { sentMs: NOW - 5 * MINUTE },
    );
    const history = [
      deletion,
      tagged(NOW - MINUTE, null),
      row("ADCS_TARGET", SOFIA, { sentMs: NOW - 10 * MINUTE }),
    ];

    expect(knownPlace(history, null, NOW)).toEqual(SOFIA_PLACE);
  });

  it("reads a time-tagged Command's time on the onboard clock, which runs fast", () => {
    const ran = tagged(NOW + 20_000, "Ran 09:44:20.0 onboard · COMPLETED");
    const history = [row("ADCS_TARGET", SOFIA, { sentMs: NOW - 10_000 }), ran];

    // It ran 32 s ago by the Sim Clock, before the one sent directly.
    expect(knownPlace(history, FAST, NOW)).toEqual(SOFIA_PLACE);
    expect(knownPlace([tagged(NOW + 20_000, null)], FAST, NOW)).toBeNull();
  });

  const image = (how: Partial<HistoryRow> = {}) => row("IMG_CAPTURE", { bands: "PAN" }, how);
  const expects = (
    history: HistoryRow[],
    how: Partial<Parameters<typeof imageExpected>[0]> = {},
  ) => {
    const heard = { snapshot: snapshot("NADIR", LEVEL), offset: null, lastImageAtMs: null };
    return imageExpected({ history, ...heard, nowMs: NOW, ...how });
  };

  it("expects a time-tagged Image's turn from 5 minutes before, while the schedule runs", () => {
    const due = (inMs: number) => [image({ runAtMs: NOW + inMs })];
    const suspended = snapshot("NADIR", LEVEL, { SCHEDULE_STATE: "SUSPENDED" });

    expect(expects(due(4 * MINUTE))).toBe(true);
    expect(expects(due(6 * MINUTE))).toBe(false);
    expect(expects(due(-MINUTE))).toBe(false);
    expect(expects(due(4 * MINUTE), { snapshot: suspended })).toBe(false);
  });

  it("counts those 5 minutes on the onboard clock too", () => {
    const due = [image({ runAtMs: NOW + 5.5 * MINUTE })];

    expect(expects(due)).toBe(false);
    expect(expects(due, { offset: FAST })).toBe(true);
    expect(expects([image({ runAtMs: NOW + 40_000 })], { offset: FAST })).toBe(false);
  });

  it("expects no turn for an entry taken off the Onboard Schedule", () => {
    const entry = image({ runAtMs: NOW + 4 * MINUTE, sequenceCount: 77 });
    const deletion = (stage: HistoryRow["stage"], count = "77") =>
      row(
        "SCHEDULE_DELETE",
        { entry_apid: "100", entry_sequence_count: count },
        { stage, sentMs: NOW - 1000 },
      );

    expect(expects([deletion("COMPLETED"), entry])).toBe(false);
    expect(expects([deletion("FAILED"), entry])).toBe(true);
    expect(expects([deletion("COMPLETED", "78"), entry])).toBe(true);
  });

  it("waits as long as the spacecraft does for an Image sent now, and no longer", () => {
    expect(expects([image({ sentMs: NOW - 4 * MINUTE })])).toBe(true);
    expect(expects([image({ sentMs: NOW - 6 * MINUTE })])).toBe(false);
  });
});
