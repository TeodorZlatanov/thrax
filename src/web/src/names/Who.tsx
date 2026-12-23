import type { MadeBy } from "./madeBy";
import { useNameOf } from "./useNames";
import "./Who.css";

/** Who did it, after its time; nothing for what nobody did, or from before there were accounts. */
export function Who({ by, prefix = "" }: { by: MadeBy | null | undefined; prefix?: string }) {
  const name = useNameOf(by);
  if (name === null) return null;
  return (
    <span className="who">
      {prefix}
      {name}
    </span>
  );
}
