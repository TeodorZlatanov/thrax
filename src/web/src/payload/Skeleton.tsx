/** Card-shaped placeholder rows while a card's source hasn't answered yet. */
export function Skeleton({ rows }: { rows: number }) {
  return (
    <div className="payload-skeleton" aria-busy="true">
      {Array.from({ length: rows }, (_, row) => (
        <span key={row} className="skeleton" />
      ))}
    </div>
  );
}
