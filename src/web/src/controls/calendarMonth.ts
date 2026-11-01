/** Calendar arithmetic on UTC days, `YYYY-MM-DD`, for the `DatePicker`. */

const DAY_MS = 86_400_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH_NAMES = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

/** A month, as the calendar shows it: its year and its month, 0 for January. */
export type CalendarMonth = { year: number; month: number };

/** The weekday names, Monday first, as the calendar heads its columns. */
export const WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"] as const;

function dayAt(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

function msOf(day: string): number {
  return Date.parse(`${day}T00:00:00Z`);
}

/** The month a day is in. */
export function monthOf(day: string): CalendarMonth {
  const date = new Date(msOf(day));
  return { year: date.getUTCFullYear(), month: date.getUTCMonth() };
}

/** The month `count` months after `month`; a negative count goes back. */
export function addMonths(month: CalendarMonth, count: number): CalendarMonth {
  const date = new Date(Date.UTC(month.year, month.month + count, 1));
  return { year: date.getUTCFullYear(), month: date.getUTCMonth() };
}

/** The day `count` days after `day`; a negative count goes back. */
export function addDays(day: string, count: number): string {
  return dayAt(msOf(day) + count * DAY_MS);
}

/**
 * Every day the calendar shows for `month`, in whole weeks from Monday: the month's days, with
 * the end of the month before and the start of the month after filling its first and last week.
 */
export function calendarDays(month: CalendarMonth): string[] {
  const first = Date.UTC(month.year, month.month, 1);
  const last = Date.UTC(month.year, month.month + 1, 0);
  // getUTCDay counts from Sunday; the calendar's weeks start on Monday.
  const start = first - ((new Date(first).getUTCDay() + 6) % 7) * DAY_MS;
  const end = last + ((7 - new Date(last).getUTCDay()) % 7) * DAY_MS;
  const days: string[] = [];
  for (let ms = start; ms <= end; ms += DAY_MS) days.push(dayAt(ms));
  return days;
}

/** Whether `day` is in `month`. */
export function isInMonth(day: string, month: CalendarMonth): boolean {
  const { year, month: dayMonth } = monthOf(day);
  return year === month.year && dayMonth === month.month;
}

/** The month's name and year, the calendar's heading: "November 2026". */
export function monthHeading(month: CalendarMonth): string {
  return `${MONTH_NAMES[month.month]} ${month.year}`;
}

/** A day as the trigger shows it: "1 Nov 2026". */
export function dayText(day: string): string {
  const date = new Date(msOf(day));
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]} ${date.getUTCFullYear()}`;
}
