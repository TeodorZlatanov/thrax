/** One field of a form about an account. */
export type Field = {
  name: "name" | "username" | "current" | "password";
  label: string;
  /** What to say when it is left empty. */
  missing: string;
  autoComplete: string;
  help?: string;
};

/** The fields about an account, each the same wherever it stands. */
export const FIELDS = {
  name: { name: "name", label: "Name", missing: "Enter your name.", autoComplete: "name" },
  username: {
    name: "username",
    label: "Username",
    missing: "Enter your username.",
    autoComplete: "username",
  },
  password: {
    name: "password",
    label: "Password",
    missing: "Enter your password.",
    autoComplete: "current-password",
  },
  currentPassword: {
    name: "current",
    label: "Current password",
    missing: "Enter your current password.",
    autoComplete: "current-password",
  },
  newPassword: {
    name: "password",
    label: "Password",
    missing: "Choose a password.",
    autoComplete: "new-password",
    help: "At least 12 characters",
  },
} as const satisfies Record<string, Field>;

/** "11:42" until `untilMs`; null once it has passed. */
export function timeLeft(untilMs: number, nowMs: number): string | null {
  const seconds = Math.ceil((untilMs - nowMs) / 1000);
  if (seconds <= 0) return null;
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
