import { test as base, expect } from "@playwright/test";

type FlowOptions = {
  /** Console errors the flow provokes, such as the browser's note of a refused request. */
  provokedErrors: RegExp[];
};

// A flow fails on an error its pages report, whatever else it finds on them.
export const test = base.extend<FlowOptions>({
  provokedErrors: [[], { option: true }],
  page: async ({ page, provokedErrors }, provide) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") {
        errors.push(message.text());
      }
    });
    await provide(page);
    expect(
      errors.filter(
        (error) => !provokedErrors.some((provoked) => provoked.test(error)),
      ),
    ).toEqual([]);
  },
});

export { expect };
