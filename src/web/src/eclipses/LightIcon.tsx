/** The Lucide icons for sunlight and eclipse, at the design brief's 1.75 px stroke. */
export type LightIconName = "sun" | "moon" | "sunset" | "sunrise" | "sun-moon";

const RAYS = (
  <>
    <path d="M12 2v2" />
    <path d="M12 20v2" />
    <path d="m4.93 4.93 1.41 1.41" />
    <path d="m17.66 17.66 1.41 1.41" />
    <path d="M2 12h2" />
    <path d="M20 12h2" />
    <path d="m6.34 17.66-1.41 1.41" />
    <path d="m19.07 4.93-1.41 1.41" />
  </>
);

const HORIZON = (
  <>
    <path d="m4.93 10.93 1.41 1.41" />
    <path d="M2 18h2" />
    <path d="M20 18h2" />
    <path d="m19.07 10.93-1.41 1.41" />
    <path d="M22 22H2" />
    <path d="M16 18a4 4 0 0 0-8 0" />
  </>
);

const SHAPES: Record<LightIconName, React.ReactNode> = {
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      {RAYS}
    </>
  ),
  moon: <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />,
  sunset: (
    <>
      <path d="M12 10V2" />
      <path d="m16 6-4 4-4-4" />
      {HORIZON}
    </>
  ),
  sunrise: (
    <>
      <path d="M12 2v8" />
      <path d="m8 6 4-4 4 4" />
      {HORIZON}
    </>
  ),
  "sun-moon": (
    <>
      <path d="M12 8a2.83 2.83 0 0 0 4 4 4 4 0 1 1-4-4" />
      {RAYS}
    </>
  ),
};

/** A sunlight or eclipse icon; decorative, since a word always goes with it. */
export function LightIcon({ name, size }: { name: LightIconName; size: number }) {
  return (
    <svg
      className="light-icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {SHAPES[name]}
    </svg>
  );
}
