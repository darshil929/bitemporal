import { expect, test } from "./flow";

// The last day of the seed dataset, whose figures are published.
const LAST_DAY = "31 Dec 2025";
const HDFC_BANK = "INE040A01034";
const KP_GREEN_ENGINEERING = "INE0QVH01025";

test("the dashboard states the day and opens a mover", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByText(`As of ${LAST_DAY}`)).toBeVisible();
  await expect(page.getByText("BSE complete")).toBeVisible();
  await expect(page.getByText("NSE complete")).toBeVisible();
  await expect(
    page.getByText(
      new RegExp(`^\\d+ instruments trading on ${LAST_DAY}, each`),
    ),
  ).toBeVisible();

  const mover = page
    .getByRole("table", { name: "Moved most, up" })
    .getByRole("link")
    .first();
  const name = await mover.innerText();
  await mover.click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
});

test("an instrument listed at both venues switches between them", async ({
  page,
}) => {
  await page.goto(`/instrument/${HDFC_BANK}`);
  const venues = page.getByRole("group", { name: "Venue" });
  const closes: string[] = [];

  for (const venue of ["BSE", "NSE"]) {
    await venues.getByRole("link", { name: venue }).click();
    await expect(page.getByText(`${venue} close, ${LAST_DAY}`)).toBeVisible();
    await expect(page.locator("canvas").first()).toBeVisible();
    await expect(page.getByText(/^Median \d+ bps/)).toBeVisible();
    closes.push(
      await page.locator("section", { has: page.locator("h1") }).innerText(),
    );
  }
  expect(closes[0]).not.toBe(closes[1]);
});

test("an instrument listed at BSE alone says so beside its chart", async ({
  page,
}) => {
  await page.goto(`/instrument/${KP_GREEN_ENGINEERING}`);

  await expect(page.getByText("Listed at BSE only")).toBeVisible();
  await expect(page.getByText(`BSE close, ${LAST_DAY}`)).toBeVisible();
  await expect(page.locator("canvas").first()).toBeVisible();
  await expect(page.getByRole("group", { name: "Venue" })).toHaveCount(0);
});
