import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { CopyLink } from "@/app/(app)/screener/CopyLink";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function clipboardThat(writeText: () => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText },
    configurable: true,
  });
}

test("the address is copied and the button says so, then offers to copy again", async () => {
  vi.useFakeTimers();
  const writeText = vi.fn(async () => {});
  clipboardThat(writeText);
  render(<CopyLink />);

  await act(async () => fireEvent.click(screen.getByRole("button")));

  expect(writeText).toHaveBeenCalledWith(window.location.href);
  expect(screen.getByRole("button").textContent).toBe("Link copied");
  act(() => vi.advanceTimersByTime(2000));
  expect(screen.getByRole("button").textContent).toBe("Copy link");
});

test("a browser refusing the clipboard copies from a selection, and says where both fail", async () => {
  clipboardThat(async () => {
    throw new Error("Write permission denied.");
  });
  const execCommand = vi.fn(() => true);
  Object.defineProperty(document, "execCommand", {
    value: execCommand,
    configurable: true,
  });
  render(<CopyLink />);

  await act(async () => fireEvent.click(screen.getByRole("button")));
  expect(execCommand).toHaveBeenCalledWith("copy");
  expect(screen.getByRole("button").textContent).toBe("Link copied");

  execCommand.mockReturnValue(false);
  cleanup();
  render(<CopyLink />);
  await act(async () => fireEvent.click(screen.getByRole("button")));
  expect(screen.getByRole("button").textContent).toBe(
    "The link could not be copied",
  );
});
