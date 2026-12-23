/** Stands in for a table's rows until the first answer. */
export function SkeletonRows() {
  return (
    <div className="accounts-skeleton" aria-hidden="true">
      {[0, 1, 2].map((row) => (
        <span key={row} />
      ))}
    </div>
  );
}
