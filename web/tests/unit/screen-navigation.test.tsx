import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test } from "vitest";

import {
  ScreenNavigation,
  ScreenResults,
} from "@/app/(app)/screener/ScreenNavigation";

beforeEach(() => window.history.pushState({}, "", "/screener?c=a"));
afterEach(cleanup);

function screenAt(search: string) {
  return (
    <ScreenNavigation search={search}>
      {["c=b", "c=a"].map((next) => (
        <a
          key={next}
          href={`/screener?${next}`}
          onClick={(event) => event.preventDefault()}
        >
          {next}
        </a>
      ))}
      <ScreenResults>
        <p>results</p>
      </ScreenResults>
    </ScreenNavigation>
  );
}

const isBusy = () =>
  screen.getByText("results").closest("[aria-busy]")?.getAttribute("aria-busy");

test("a link to another screen holds the results until the page shows it", () => {
  const { rerender } = render(screenAt("c=a"));

  fireEvent.click(screen.getByText("c=a"));
  expect(isBusy()).toBe("false");
  fireEvent.click(screen.getByText("c=b"), { metaKey: true });
  expect(isBusy()).toBe("false");
  fireEvent.click(screen.getByText("c=b"));
  expect(isBusy()).toBe("true");

  rerender(screenAt("c=b"));
  expect(isBusy()).toBe("false");
});
