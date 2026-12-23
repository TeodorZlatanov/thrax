import { SPACECRAFT_COLOURS } from "../mission/fleetApi";
import type { GlobeScene, GlobeSpacecraft } from "../orbit/globe/drawGlobe";
import type { Ring } from "../orbit/globe/track";
import { ALL_LAYERS_ON } from "../orbit/layers";

const RADIANS = Math.PI / 180;
const EARTH_RADIUS_KM = 6378.137;
const EARTH_GRAVITY_KM3_S2 = 398_600.4418;
const SIDEREAL_DAY_S = 86_164.0905;

/** Forty seconds of flight for each one on the page: a turn of the lowest orbit takes 2.4 min. */
export const TIMES_REAL_SPEED = 40;
const STEPS = 180;

/** The point of the Earth that faces the viewer as the page opens: Plana's side of it. */
const OPENS_ON = { longitudeDeg: 24, latitudeDeg: 20 };
/** Where the Sun stands in the sky, which the Earth turns under: from the left, a little south. */
const SUN = { longitudeDeg: -35, latitudeDeg: -15 };

/** A circular orbit, made up for the page. Angles are held still against the stars. */
type Orbit = {
  colour: string;
  altitudeKm: number;
  inclinationDeg: number;
  /** Where it crosses the equator northward. */
  nodeDeg: number;
  /** How far along the orbit it starts, from that crossing. */
  startsAtDeg: number;
};

/**
 * Not Thrax's fleet: nobody is signed in, so nothing of the mission may show. They differ enough
 * in height and tilt to tell apart.
 */
const ORBITS: readonly Orbit[] = [
  {
    colour: SPACECRAFT_COLOURS.white,
    altitudeKm: 500,
    inclinationDeg: 97.4,
    nodeDeg: 30,
    startsAtDeg: 20,
  },
  {
    colour: SPACECRAFT_COLOURS.pink,
    altitudeKm: 700,
    inclinationDeg: 52,
    nodeDeg: -40,
    startsAtDeg: 75,
  },
  {
    colour: SPACECRAFT_COLOURS.teal,
    altitudeKm: 900,
    inclinationDeg: 74,
    nodeDeg: 105,
    startsAtDeg: 200,
  },
  {
    colour: SPACECRAFT_COLOURS.lime,
    altitudeKm: 1200,
    inclinationDeg: 28,
    nodeDeg: 150,
    startsAtDeg: 230,
  },
];

/** How long an orbit takes, in seconds of flight. */
export function periodS(altitudeKm: number): number {
  return 2 * Math.PI * Math.sqrt((EARTH_RADIUS_KM + altitudeKm) ** 3 / EARTH_GRAVITY_KM3_S2);
}

/** The point under an orbit, `alongDeg` from its northward crossing, with the Earth held still. */
export function pointUnder(orbit: Pick<Orbit, "inclinationDeg" | "nodeDeg">, alongDeg: number) {
  const along = alongDeg * RADIANS;
  const inclination = orbit.inclinationDeg * RADIANS;
  return {
    longitudeDeg:
      orbit.nodeDeg +
      Math.atan2(Math.cos(inclination) * Math.sin(along), Math.cos(along)) / RADIANS,
    latitudeDeg: Math.asin(Math.sin(inclination) * Math.sin(along)) / RADIANS,
  };
}

const RINGS = ORBITS.map((orbit) =>
  Array.from({ length: STEPS + 1 }, (_, step) => pointUnder(orbit, (360 * step) / STEPS)),
);

/** What the page's globe shows `elapsedS` after it opened: the scene, and what faces the viewer. */
export function simulatedScene(elapsedS: number): {
  facing: { longitudeDeg: number; latitudeDeg: number };
  scene: GlobeScene;
} {
  const flownS = elapsedS * TIMES_REAL_SPEED;
  // The viewer and the orbits hold still, and the Earth turns east under both.
  const turnedDeg = (360 * flownS) / SIDEREAL_DAY_S;
  const flying = ORBITS.map((orbit, index) => {
    const alongDeg = (orbit.startsAtDeg + (360 * flownS) / periodS(orbit.altitudeKm)) % 360;
    const here = pointUnder(orbit, alongDeg);
    const spacecraft: GlobeSpacecraft = {
      name: null,
      colour: orbit.colour,
      longitudeDeg: here.longitudeDeg - turnedDeg,
      latitudeDeg: here.latitudeDeg,
      altitudeKm: orbit.altitudeKm,
      footprintRadiusDeg:
        Math.acos(EARTH_RADIUS_KM / (EARTH_RADIUS_KM + orbit.altitudeKm)) / RADIANS,
      stale: false,
    };
    const ring: Ring = {
      points: RINGS[index].map((point) => ({
        longitudeDeg: point.longitudeDeg - turnedDeg,
        latitudeDeg: point.latitudeDeg,
        altitudeKm: orbit.altitudeKm,
      })),
      trailStart: Math.floor((alongDeg / 360) * STEPS),
    };
    return { spacecraft, ring };
  });
  const [first, ...others] = flying;
  return {
    facing: { ...OPENS_ON, longitudeDeg: OPENS_ON.longitudeDeg - turnedDeg },
    scene: {
      spacecraft: first.spacecraft,
      ring: first.ring,
      others: others.map(({ spacecraft, ring }, index) => ({
        noradId: index,
        spacecraft,
        ring,
        track: null,
        pointedAt: false,
      })),
      track: null,
      stale: false,
      sun: { ...SUN, longitudeDeg: SUN.longitudeDeg - turnedDeg },
      stations: [],
      stationStatuses: new Map(),
      layers: { ...ALL_LAYERS_ON, groundStations: false },
      steadyCountryNames: true,
      contacts: [],
      selectedPass: null,
      footprints: [],
      plannedCaptures: [],
    },
  };
}
