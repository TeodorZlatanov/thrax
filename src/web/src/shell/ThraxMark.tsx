/**
 * The Thrax mark: a globe with one orbit's ground track across it and the spacecraft on the track.
 *
 * The globe and the spacecraft take `currentColor` and the track the Accent, so the mark follows
 * the theme. The faint equator is what keeps the sine reading as a ground track rather than a
 * waveform. It is decoration (`aria-hidden`): the element around it carries the name.
 * `public/favicon.svg` draws the same shapes with the tokens' literal colours, so a change here
 * belongs there too.
 */
export function ThraxMark() {
  return (
    <svg viewBox="0 0 24 24" fill="none" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9.5" stroke="currentColor" strokeWidth="2" />
      <path d="M2.5 12h19" stroke="currentColor" strokeOpacity="0.35" strokeWidth="1.2" />
      <path
        d="M2.5 12C5.5 4.5 8.5 4.5 12 12S18.5 19.5 21.5 12"
        stroke="var(--accent)"
        strokeWidth="1.8"
      />
      <circle cx="16" cy="17.4" r="2" fill="currentColor" />
    </svg>
  );
}
