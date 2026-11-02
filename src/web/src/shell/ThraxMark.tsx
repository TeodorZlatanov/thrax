import { useId } from "react";

/** One orbit, tilted as seen from beside its plane, centred under the T's crossbar. */
const ORBIT_TILT = "rotate(-18 12 13.5)";
const ORBIT_NEAR_HALF = "M1.5 13.5A10.5 4.2 0 0 0 22.5 13.5";
const ORBIT_FAR_HALF = "M1.5 13.5A10.5 4.2 0 0 1 22.5 13.5";
const LETTER_T = "M5.5 3.5h13M12 3.5v18";

/**
 * The Thrax mark: a T with a spacecraft's orbit passing behind its stem and in front of it.
 *
 * The letter takes `currentColor` and the orbit the Accent, so the mark follows the theme. It is
 * decoration (`aria-hidden`): the element around it carries the name. `public/favicon.svg` draws
 * the same shapes with the tokens' literal colours, so a change here belongs there too.
 */
export function ThraxMark() {
  // React's ids hold colons, which a `url(#...)` reference can't carry.
  const id = useId().replace(/[^a-zA-Z0-9-]/g, "");
  const behindStem = `${id}-behind-stem`;
  const underNearHalf = `${id}-under-near-half`;
  return (
    <svg viewBox="0 0 24 24" fill="none" strokeLinecap="round" aria-hidden="true">
      <defs>
        {/* Gaps cut around whichever shape passes in front, so the crossings read as depth. */}
        <mask id={behindStem} maskUnits="userSpaceOnUse">
          <rect width="24" height="24" fill="#fff" />
          <path d="M12 3.5v18" stroke="#000" strokeWidth="5" />
        </mask>
        <mask id={underNearHalf} maskUnits="userSpaceOnUse">
          <rect width="24" height="24" fill="#fff" />
          <path d={ORBIT_NEAR_HALF} transform={ORBIT_TILT} stroke="#000" strokeWidth="4.4" />
        </mask>
      </defs>
      <path
        d={ORBIT_FAR_HALF}
        transform={ORBIT_TILT}
        stroke="var(--accent)"
        strokeWidth="1.7"
        mask={`url(#${behindStem})`}
      />
      <path d={LETTER_T} stroke="currentColor" strokeWidth="2.4" mask={`url(#${underNearHalf})`} />
      <g transform={ORBIT_TILT}>
        <path d={ORBIT_NEAR_HALF} stroke="var(--accent)" strokeWidth="1.7" />
        <circle cx="4.9" cy="16.6" r="2" fill="currentColor" />
      </g>
    </svg>
  );
}
