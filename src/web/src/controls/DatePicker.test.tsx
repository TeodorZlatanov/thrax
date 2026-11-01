import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DatePicker } from "./DatePicker";

afterEach(cleanup);

function renderPicker(value = "2026-10-28") {
  const onChange = vi.fn();
  render(
    <DatePicker
      label="Day (UTC)"
      value={value}
      today="2026-11-01"
      max="2026-11-01"
      onChange={onChange}
    />,
  );
  return { onChange, trigger: screen.getByRole("button", { name: /Day \(UTC\)/ }) };
}

describe("DatePicker", () => {
  it("shows the day and opens on its month, with the day chosen", () => {
    const { trigger } = renderPicker();

    expect(trigger.textContent).toBe("28 Oct 2026");
    fireEvent.click(trigger);

    expect(screen.getByRole("grid", { name: "October 2026" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "28 Oct 2026" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("chooses a day on click and closes", () => {
    const { onChange, trigger } = renderPicker();
    fireEvent.click(trigger);

    fireEvent.click(screen.getByRole("button", { name: "30 Oct 2026" }));

    expect(onChange).toHaveBeenCalledWith("2026-10-30");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("can't choose a day after the last one", () => {
    const { onChange, trigger } = renderPicker();
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));

    const after = screen.getByRole("button", { name: "2 Nov 2026" });
    fireEvent.click(after);

    expect((after as HTMLButtonElement).disabled).toBe(true);
    expect(onChange).not.toHaveBeenCalled();
  });

  it("chooses today from the foot", () => {
    const { onChange, trigger } = renderPicker();
    fireEvent.click(trigger);

    fireEvent.click(screen.getByRole("button", { name: "Today" }));

    expect(onChange).toHaveBeenCalledWith("2026-11-01");
  });

  it("moves by day and by week with the arrow keys", () => {
    const { onChange, trigger } = renderPicker();
    fireEvent.click(trigger);
    const calendar = screen.getByRole("dialog");

    fireEvent.keyDown(calendar, { key: "ArrowRight" });
    fireEvent.keyDown(calendar, { key: "ArrowUp" });

    expect(screen.getByRole("button", { name: "22 Oct 2026" }).tabIndex).toBe(0);
    fireEvent.click(screen.getByRole("button", { name: "22 Oct 2026" }));
    expect(onChange).toHaveBeenCalledWith("2026-10-22");
  });

  it("closes on Esc", () => {
    const { trigger } = renderPicker();
    fireEvent.click(trigger);

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
