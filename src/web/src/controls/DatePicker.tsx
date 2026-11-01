import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import {
  WEEKDAYS,
  addDays,
  addMonths,
  calendarDays,
  dayText,
  isInMonth,
  monthHeading,
  monthOf,
} from "./calendarMonth";
import "./DatePicker.css";

type DatePickerProps = {
  label: string;
  /** The chosen day, `YYYY-MM-DD`. */
  value: string;
  /** Today, `YYYY-MM-DD`: marked on the calendar, and what Today chooses. */
  today: string;
  /** The last day that can be chosen, `YYYY-MM-DD`; later days show but can't be chosen. */
  max?: string;
  onChange: (day: string) => void;
};

type Placement = { top: number; left: number };

const GAP_PX = 4;
const EDGE_PX = 8;

/**
 * Under the trigger, or above it when there is more room there. It lines up with the trigger's
 * left edge, or its right edge when that would run past the window's.
 */
function placeCalendar(trigger: DOMRect, calendar: { width: number; height: number }): Placement {
  const roomBelow = window.innerHeight - trigger.bottom;
  const above = roomBelow < calendar.height + GAP_PX && trigger.top > roomBelow;
  const fitsLeftAligned = trigger.left + calendar.width <= window.innerWidth - EDGE_PX;
  return {
    top: above ? trigger.top - calendar.height - GAP_PX : trigger.bottom + GAP_PX,
    left: Math.max(EDGE_PX, fitsLeftAligned ? trigger.left : trigger.right - calendar.width),
  };
}

const KEY_STEPS: Record<string, number> = {
  ArrowLeft: -1,
  ArrowRight: 1,
  ArrowUp: -7,
  ArrowDown: 7,
};

/**
 * The date field every Thrax screen uses: a button showing the day, which opens a month
 * calendar. Arrow keys move between days, Page Up and Page Down between months, Esc closes it.
 * The calendar is portalled to the body so a panel's overflow can't clip it.
 */
export function DatePicker({ label, value, today, max, onChange }: DatePickerProps) {
  const id = useId();
  const labelId = `${id}-label`;
  const calendarId = `${id}-calendar`;
  const triggerRef = useRef<HTMLButtonElement>(null);
  const calendarRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [focusedDay, setFocusedDay] = useState(value);
  const [shownMonth, setShownMonth] = useState(() => monthOf(value));
  const [placement, setPlacement] = useState<Placement | null>(null);

  const isAfterMax = (day: string) => max !== undefined && day > max;
  const openCalendar = () => {
    setFocusedDay(value);
    setShownMonth(monthOf(value));
    setOpen(true);
  };
  const close = ({ refocus }: { refocus: boolean }) => {
    setOpen(false);
    setPlacement(null);
    if (refocus) triggerRef.current?.focus();
  };
  const choose = (day: string) => {
    if (isAfterMax(day)) return;
    if (day !== value) onChange(day);
    close({ refocus: true });
  };
  const focusDay = (day: string) => {
    if (isAfterMax(day)) return;
    setFocusedDay(day);
    setShownMonth(monthOf(day));
  };

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      if (triggerRef.current === null || calendarRef.current === null) return;
      const calendar = calendarRef.current;
      setPlacement(
        placeCalendar(triggerRef.current.getBoundingClientRect(), {
          width: calendar.offsetWidth,
          height: calendar.offsetHeight,
        }),
      );
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const closeOnOutsidePress = (event: PointerEvent) => {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target) || calendarRef.current?.contains(target)) return;
      close({ refocus: false });
    };
    document.addEventListener("pointerdown", closeOnOutsidePress);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePress);
  }, [open]);

  // The focused day takes the keyboard focus, so the arrow keys and a screen reader follow it.
  useEffect(() => {
    if (!open || placement === null) return;
    calendarRef.current?.querySelector<HTMLButtonElement>(`[data-day="${focusedDay}"]`)?.focus();
  }, [open, placement, focusedDay, shownMonth]);

  const onCalendarKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const step = KEY_STEPS[event.key];
    if (step !== undefined) focusDay(addDays(focusedDay, step));
    else if (event.key === "PageUp" || event.key === "PageDown") {
      const month = addMonths(shownMonth, event.key === "PageUp" ? -1 : 1);
      setShownMonth(month);
      setFocusedDay(calendarDays(month).find((day) => isInMonth(day, month)) ?? focusedDay);
    } else if (event.key === "Escape") {
      // Marked as handled, so Esc closes the calendar without also leaving a screen.
      close({ refocus: true });
      event.stopPropagation();
    } else if (event.key === "Tab") {
      close({ refocus: false });
      return;
    } else return;
    event.preventDefault();
  };

  return (
    <div className="date-field">
      <span id={labelId} className="date-label">
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        className="date-trigger"
        aria-labelledby={`${labelId} ${id}-value`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? calendarId : undefined}
        onClick={() => (open ? close({ refocus: false }) : openCalendar())}
      >
        <svg className="date-icon" viewBox="0 0 24 24" aria-hidden="true">
          {/* Lucide calendar. */}
          <rect x="3" y="4" width="18" height="18" rx="2" />
          <path d="M16 2v4M8 2v4M3 10h18" />
        </svg>
        <span id={`${id}-value`} className="date-value">
          {dayText(value)}
        </span>
      </button>
      {open &&
        createPortal(
          <div
            ref={calendarRef}
            id={calendarId}
            role="dialog"
            aria-label={`Choose ${label.toLowerCase()}`}
            className="date-calendar"
            style={placement === null ? { visibility: "hidden" } : placement}
            onKeyDown={onCalendarKeyDown}
          >
            <div className="date-calendar-head">
              <button
                type="button"
                className="date-step"
                aria-label="Previous month"
                onClick={() => setShownMonth(addMonths(shownMonth, -1))}
              >
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m15 18-6-6 6-6" />
                </svg>
              </button>
              <span className="date-month" aria-live="polite">
                {monthHeading(shownMonth)}
              </span>
              <button
                type="button"
                className="date-step"
                aria-label="Next month"
                onClick={() => setShownMonth(addMonths(shownMonth, 1))}
              >
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m9 18 6-6-6-6" />
                </svg>
              </button>
            </div>
            <div className="date-grid" role="grid" aria-label={monthHeading(shownMonth)}>
              <div role="row" className="date-week">
                {WEEKDAYS.map((weekday) => (
                  <span key={weekday} role="columnheader" className="date-weekday">
                    {weekday}
                  </span>
                ))}
              </div>
              {weeksOf(calendarDays(shownMonth)).map((week) => (
                <div key={week[0]} role="row" className="date-week">
                  {week.map((day) => (
                    <span key={day} role="gridcell">
                      <button
                        type="button"
                        data-day={day}
                        className={[
                          "date-day",
                          isInMonth(day, shownMonth) ? "" : "outside",
                          day === today ? "today" : "",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                        aria-label={dayText(day)}
                        aria-pressed={day === value}
                        aria-current={day === today ? "date" : undefined}
                        disabled={isAfterMax(day)}
                        tabIndex={day === focusedDay ? 0 : -1}
                        onClick={() => choose(day)}
                      >
                        {Number(day.slice(8))}
                      </button>
                    </span>
                  ))}
                </div>
              ))}
            </div>
            <div className="date-calendar-foot">
              <button type="button" className="date-today" onClick={() => choose(today)}>
                Today
              </button>
            </div>
          </div>,
          document.body,
        )}
    </div>
  );
}

function weeksOf(days: string[]): string[][] {
  const weeks: string[][] = [];
  for (let start = 0; start < days.length; start += 7) weeks.push(days.slice(start, start + 7));
  return weeks;
}
