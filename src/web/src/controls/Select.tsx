import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import "./Select.css";

/** One choice in a `Select`. */
export type SelectOption<T extends string> = { value: T; label: string };

type SelectProps<T extends string> = {
  label: string;
  value: T;
  options: readonly SelectOption<T>[];
  onChange: (value: T) => void;
  /** "hidden" keeps the label for screen readers only, where a heading beside it says enough. */
  labelDisplay?: "shown" | "hidden";
};

type Placement = { top: number; left: number; minWidth: number; above: boolean };

const GAP_PX = 4;
const MIN_WIDTH_PX = 120;
const EDGE_PX = 8;

/**
 * Where the list goes: under the trigger, or above it when there is more room there, and
 * never past the window's edge. The list is at least as wide as the trigger, and wider when an
 * option's name needs it.
 */
function placeList(trigger: DOMRect, list: { width: number; height: number }): Placement {
  const roomBelow = window.innerHeight - trigger.bottom;
  const above = roomBelow < list.height + GAP_PX && trigger.top > roomBelow;
  const minWidth = Math.max(trigger.width, MIN_WIDTH_PX);
  const width = Math.max(list.width, minWidth);
  return {
    top: above ? trigger.top - list.height - GAP_PX : trigger.bottom + GAP_PX,
    left: Math.max(EDGE_PX, Math.min(trigger.left, window.innerWidth - width - EDGE_PX)),
    minWidth,
    above,
  };
}

/**
 * The dropdown every Thrax screen uses: a button that opens a list of options, with the
 * keyboard behaviour of the WAI-ARIA select-only combobox. Focus stays on the button while the
 * list is open. The list is portalled to the body so a panel's overflow can't clip it, or to the
 * modal dialog it is in, as everything outside one is behind it and can't be clicked.
 */
export function Select<T extends string>({
  label,
  value,
  options,
  onChange,
  labelDisplay = "shown",
}: SelectProps<T>) {
  const id = useId();
  const labelId = `${id}-label`;
  const listId = `${id}-list`;
  const optionId = (index: number) => `${id}-option-${index}`;
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [placement, setPlacement] = useState<Placement | null>(null);
  const [host, setHost] = useState<Element>(document.body);

  const selectedIndex = Math.max(
    0,
    options.findIndex((option) => option.value === value),
  );
  const lastIndex = options.length - 1;

  const openAt = (index: number) => {
    setActiveIndex(index);
    setHost(triggerRef.current?.closest("dialog") ?? document.body);
    setOpen(true);
  };
  const close = () => {
    setOpen(false);
    setPlacement(null);
  };
  const choose = (index: number) => {
    const option = options[index];
    if (option !== undefined && option.value !== value) onChange(option.value);
    close();
  };
  const indexStartingWith = (key: string) => {
    const wanted = key.toLowerCase();
    for (let step = 1; step <= options.length; step++) {
      const index = (activeIndex + step) % options.length;
      if (options[index]?.label.toLowerCase().startsWith(wanted)) return index;
    }
    return null;
  };

  useLayoutEffect(() => {
    if (!open) return;
    // In the top layer a dialog neither clips the list nor moves where it is placed.
    // Set here rather than in the markup: without showPopover, as in a test, it would stay hidden.
    if (listRef.current && "showPopover" in listRef.current) {
      listRef.current.popover = "manual";
      listRef.current.showPopover();
    }
    const place = () => {
      if (triggerRef.current === null || listRef.current === null) return;
      const list = listRef.current;
      setPlacement(
        placeList(triggerRef.current.getBoundingClientRect(), {
          width: list.offsetWidth,
          height: list.offsetHeight,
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
      if (triggerRef.current?.contains(target) || listRef.current?.contains(target)) return;
      close();
    };
    document.addEventListener("pointerdown", closeOnOutsidePress);
    return () => document.removeEventListener("pointerdown", closeOnOutsidePress);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    listRef.current?.children[activeIndex]?.scrollIntoView?.({ block: "nearest" });
  }, [open, activeIndex]);

  const onKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const typed = event.key.length === 1 && event.key !== " " ? indexStartingWith(event.key) : null;
    if (!open) {
      if (["ArrowDown", "ArrowUp", "Enter", " "].includes(event.key)) openAt(selectedIndex);
      else if (event.key === "Home") openAt(0);
      else if (event.key === "End") openAt(lastIndex);
      else if (typed !== null) openAt(typed);
      else return;
      event.preventDefault();
      return;
    }
    if (event.key === "ArrowDown") setActiveIndex(Math.min(activeIndex + 1, lastIndex));
    else if (event.key === "ArrowUp") setActiveIndex(Math.max(activeIndex - 1, 0));
    else if (event.key === "Home") setActiveIndex(0);
    else if (event.key === "End") setActiveIndex(lastIndex);
    else if (event.key === "Enter" || event.key === " ") choose(activeIndex);
    else if (event.key === "Tab") {
      choose(activeIndex);
      return;
    } else if (event.key === "Escape") {
      // Marked as handled, so Esc closes the list without also leaving a preview.
      close();
      event.stopPropagation();
    } else if (typed !== null) setActiveIndex(typed);
    else return;
    event.preventDefault();
  };

  return (
    <div className="select-field">
      <span id={labelId} className={labelDisplay === "shown" ? "select-label" : "visually-hidden"}>
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        className="select-trigger"
        role="combobox"
        aria-labelledby={labelId}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? optionId(activeIndex) : undefined}
        onClick={() => (open ? close() : openAt(selectedIndex))}
        onKeyDown={onKeyDown}
      >
        <span className="select-value">{options[selectedIndex]?.label}</span>
        <svg className="select-caret" viewBox="0 0 24 24" aria-hidden="true">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open &&
        createPortal(
          <ul
            ref={listRef}
            id={listId}
            role="listbox"
            aria-labelledby={labelId}
            className={`select-list${placement?.above ? " above" : ""}`}
            style={
              placement === null
                ? { visibility: "hidden" }
                : { top: placement.top, left: placement.left, minWidth: placement.minWidth }
            }
          >
            {options.map((option, index) => (
              <li
                key={option.value}
                id={optionId(index)}
                role="option"
                aria-selected={index === selectedIndex}
                className={`select-option${index === activeIndex ? " active" : ""}`}
                onPointerMove={() => setActiveIndex(index)}
                // Keeps focus on the trigger, where the keyboard handling lives.
                onPointerDown={(event) => event.preventDefault()}
                onClick={() => choose(index)}
              >
                <span className="select-option-label">{option.label}</span>
                {index === selectedIndex && (
                  <svg className="select-check" viewBox="0 0 24 24" aria-hidden="true">
                    <path d="M20 6 9 17l-5-5" />
                  </svg>
                )}
              </li>
            ))}
          </ul>,
          host,
        )}
    </div>
  );
}
