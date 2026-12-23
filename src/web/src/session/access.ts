/** What an account may do beside looking, as an Account manager gives it. */
export type Access = { isOperator: boolean; isInstructor: boolean; managesAccounts: boolean };

/** Each part of an access as the screens write it, in the order they list it. */
export const ACCESS_NAMES: readonly { part: keyof Access; name: string }[] = [
  { part: "isOperator", name: "Operator" },
  { part: "isInstructor", name: "Instructor" },
  { part: "managesAccounts", name: "Account manager" },
];

/** Check an access as the accounts service writes it. */
export function parseAccess(value: unknown): Access {
  const access = value as Record<string, unknown> | null;
  if (
    typeof access !== "object" ||
    typeof access?.is_operator !== "boolean" ||
    typeof access.is_instructor !== "boolean" ||
    typeof access.manages_accounts !== "boolean"
  ) {
    throw new Error("Not an access");
  }
  return {
    isOperator: access.is_operator,
    isInstructor: access.is_instructor,
    managesAccounts: access.manages_accounts,
  };
}

/** An access as the accounts service reads it. */
export function accessBody(access: Access): Record<string, boolean> {
  return {
    is_operator: access.isOperator,
    is_instructor: access.isInstructor,
    manages_accounts: access.managesAccounts,
  };
}

/** Whether two accesses are the same. */
export function sameAccess(one: Access, other: Access): boolean {
  return ACCESS_NAMES.every(({ part }) => one[part] === other[part]);
}

/** "Operator, Instructor and Account manager"; "Viewer" for someone who only looks. */
export function accessText(access: Access): string {
  const held = ACCESS_NAMES.filter(({ part }) => access[part]).map(({ name }) => name);
  if (held.length === 0) return "Viewer";
  const last = held.at(-1);
  return held.length === 1 ? held[0] : `${held.slice(0, -1).join(", ")} and ${last}`;
}
