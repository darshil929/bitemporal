import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { DayRangeInput } from "@/components/controls/DayRangeInput";
import { ProgressList } from "@/components/status/ProgressList";

afterEach(cleanup);

test("progress list renders every state, highlights failed rows, and shows detail and value", () => {
  const { container } = render(
    <ProgressList
      rows={[
        { key: "prices", label: "Prices", state: "done", value: "12 s" },
        {
          key: "models",
          label: "Models",
          state: "running",
          detail: "About 11 min left",
        },
        { key: "features", label: "Features", state: "pending" },
        { key: "checks", label: "Checks", state: "warned", value: "1 warned" },
        {
          key: "failed",
          label: "Delivery",
          state: "failed",
          detail: "Timed out",
        },
        { key: "skipped", label: "Names", state: "skipped", value: "Not run" },
      ]}
    />,
  );
  for (const text of ["About 11 min left", "12 s", "Not run"]) {
    expect(screen.getByText(text)).toBeTruthy();
  }
  expect(
    container.querySelector('li[data-state="failed"]')?.className,
  ).toContain("bg-flag-surface");
  expect(screen.getByText("Timed out").className).toContain("text-flag");
});

test("day range input shows formatted dates, enforces bounds, navigates months, and shows errors", () => {
  const onChange = vi.fn();
  const base = {
    firstDay: "2026-10-05",
    lastDay: "2026-10-11",
    minDay: "2026-09-25",
    maxDay: "2026-10-11",
    bounds: "From 25 Sep 2026 to 11 Oct 2026",
    onChange,
  };
  const { rerender } = render(<DayRangeInput {...base} />);
  const btn = (name: string) => screen.getByRole("button", { name });
  expect([btn("First day").textContent, btn("Last day").textContent]).toEqual([
    "5 Oct 2026",
    "11 Oct 2026",
  ]);
  expect(screen.getByText(base.bounds)).toBeTruthy();

  fireEvent.click(btn("First day"));
  expect(screen.getByText("October 2026")).toBeTruthy();
  expect([
    btn("12 Oct 2026").hasAttribute("disabled"),
    btn("Next month").hasAttribute("disabled"),
  ]).toEqual([true, true]);

  fireEvent.click(btn("Previous month"));
  expect(screen.getByText("September 2026")).toBeTruthy();
  expect(btn("24 Sep 2026").hasAttribute("disabled")).toBe(true);
  fireEvent.click(btn("28 Sep 2026"));
  expect(onChange).toHaveBeenCalledWith("2026-09-28", "2026-10-11");

  fireEvent.click(btn("Last day"));
  fireEvent.click(btn("3 Oct 2026"));
  expect(onChange).toHaveBeenCalledWith("2026-10-03", "2026-10-03");

  rerender(
    <DayRangeInput
      {...base}
      error="The end day cannot come before the start day"
    />,
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "The end day cannot come before the start day",
  );
  expect(screen.queryByText(base.bounds)).toBeNull();
});
