import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Select } from "./Select";

const STATIONS = [
  { value: "", label: "All stations" },
  { value: "plana", label: "Plana" },
  { value: "svalbard", label: "Svalbard" },
  { value: "dubbo", label: "Dubbo" },
];

afterEach(cleanup);

function renderSelect(value = "") {
  const onChange = vi.fn();
  render(<Select label="Station" value={value} options={STATIONS} onChange={onChange} />);
  return { onChange, trigger: screen.getByRole("combobox", { name: "Station" }) };
}

function activeOption(trigger: HTMLElement) {
  const id = trigger.getAttribute("aria-activedescendant");
  return id === null ? null : document.getElementById(id)?.textContent;
}

describe("Select", () => {
  it("shows the chosen option and opens its list on click", () => {
    const { trigger } = renderSelect("plana");

    expect(trigger.textContent).toBe("Plana");
    fireEvent.click(trigger);

    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("option", { name: "Plana" }).getAttribute("aria-selected")).toBe(
      "true",
    );
  });

  it("chooses an option on click and closes", () => {
    const { onChange, trigger } = renderSelect();
    fireEvent.click(trigger);

    fireEvent.click(screen.getByRole("option", { name: "Svalbard" }));

    expect(onChange).toHaveBeenCalledWith("svalbard");
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("moves through the options with the arrow keys and chooses with Enter", () => {
    const { onChange, trigger } = renderSelect();

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(activeOption(trigger)).toBe("All stations");
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "Enter" });

    expect(onChange).toHaveBeenCalledWith("svalbard");
  });

  it("closes on Escape without choosing, and marks the key as handled", () => {
    const { onChange, trigger } = renderSelect();
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });

    const handled = !fireEvent.keyDown(trigger, { key: "Escape" });

    expect(handled).toBe(true);
    expect(onChange).not.toHaveBeenCalled();
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
  });

  it("jumps to the next option starting with a typed letter", () => {
    const { trigger } = renderSelect();
    fireEvent.keyDown(trigger, { key: "ArrowDown" });

    fireEvent.keyDown(trigger, { key: "d" });

    expect(activeOption(trigger)).toBe("Dubbo");
  });

  it("closes when you press outside it", () => {
    const { trigger } = renderSelect();
    fireEvent.click(trigger);

    fireEvent.pointerDown(document.body);

    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("opens its list inside the modal dialog it is in, as one outside can't be clicked", () => {
    render(
      <dialog open>
        <Select
          label="Model"
          value="6U"
          options={[
            { value: "6U", label: "6U" },
            { value: "16U", label: "16U" },
          ]}
          onChange={vi.fn()}
        />
      </dialog>,
    );

    fireEvent.click(screen.getByRole("combobox"));

    expect(screen.getByRole("listbox", { hidden: true }).closest("dialog")).not.toBeNull();
  });
});
