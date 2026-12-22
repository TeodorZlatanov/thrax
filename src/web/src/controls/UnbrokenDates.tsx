import { Fragment } from "react";

const DATE = /(\d{4}-\d{2}-\d{2}(?:T[\d:.]+Z?)?)/;

/**
 * `text` with its ISO dates kept whole: a browser may break a line after any hyphen, which cuts a
 * date in two. The line can still break just before each date.
 */
export function UnbrokenDates({ text }: { text: string }) {
  // Splitting on a captured pattern puts the dates at the odd places.
  return text.split(DATE).map((part, index) =>
    index % 2 === 0 ? (
      // The parts never reorder: they are places in one text.
      // oxlint-disable-next-line react/no-array-index-key
      <Fragment key={index}>{part}</Fragment>
    ) : (
      // oxlint-disable-next-line react/no-array-index-key
      <Fragment key={index}>
        <wbr />
        <span className="unbroken">{part}</span>
      </Fragment>
    ),
  );
}
