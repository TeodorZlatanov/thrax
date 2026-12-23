import { useSession } from "./useSession";

/** A role beside Viewer, which everyone signed in is. */
export type HeldRole = "operator" | "instructor";

/** What someone acts as. */
export type Role = "viewer" | HeldRole;

/** Each role as the screens write it. */
export const ROLE_NAMES: Record<Role, string> = {
  viewer: "Viewer",
  operator: "Operator",
  instructor: "Instructor",
};

/**
 * Whether someone acts as `role` now, to show what they may do. The gate decides it for real, on
 * every request. A screen shown without the session gate, as in tests, may do everything.
 */
export function useActsAs(role: HeldRole): boolean {
  const { account } = useSession();
  return account === null || account.actingAs === role;
}
