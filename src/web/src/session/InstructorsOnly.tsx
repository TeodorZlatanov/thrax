import { useSession } from "./useSession";

/** In the place of the Instructor screen, for anyone not acting as one: the truth stays hidden. */
export function InstructorsOnly({ onLeave }: { onLeave: () => void }) {
  const { account, actAs } = useSession();
  const holdsIt = account?.roles.includes("instructor") ?? false;
  return (
    <section className="screen" aria-labelledby="instructors-only-title">
      <header className="screen-head">
        <div>
          <h1 id="instructors-only-title">Instructor</h1>
          <p className="screen-line">
            This screen is for Instructors.{" "}
            {holdsIt ? "You're acting as Operator." : "Ask an Account manager for the role."}
          </p>
        </div>
      </header>
      <div className="form-buttons">
        {holdsIt && (
          <button type="button" className="button" onClick={() => void actAs("instructor")}>
            Act as Instructor
          </button>
        )}
        <button type="button" className="button" onClick={onLeave}>
          Open Mission Overview
        </button>
      </div>
    </section>
  );
}
