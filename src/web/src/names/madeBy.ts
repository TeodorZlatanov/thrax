/** Who made a record: their account's id, never the name, and the role they acted as. */
export type MadeBy = { account: string; role: "operator" | "instructor" };

/** Whether a record's `by` is what ops sends: someone, or nobody for what no person did. */
export function isMadeBy(value: unknown): value is MadeBy | null | undefined {
  if (value === null || value === undefined) return true;
  const by = value as Record<string, unknown>;
  return typeof by.account === "string" && (by.role === "operator" || by.role === "instructor");
}
