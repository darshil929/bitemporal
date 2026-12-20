import { expect, test } from "./flow";

const LAST_DAY = "31 Dec 2025";
const PREVIOUS_DAY = "30 Dec 2025";
const SAVED_VIEW = "Calm RSI";
const HDFC_NAME = "HDFC BANK LTD";

test("the screener adds a metric, saves the view, opens it again and removes it", async ({
  page,
}) => {
  await page.goto("/screener");

  await expect(
    page.getByRole("heading", { level: 1, name: "Screener" }),
  ).toBeVisible();
  await expect(page.getByText(`As of ${LAST_DAY}`)).toBeVisible();
  await expect(
    page.getByRole("button", { name: "View Default screen" }),
  ).toBeVisible();
  const table = page.getByRole("table", {
    name: "Instruments passing the screen",
  });
  await expect(table.getByRole("link").first()).toBeVisible();

  await page.getByRole("button", { name: "Add metric" }).click();
  await page.getByRole("option", { name: "RSI 14" }).click();
  const threshold = page.getByLabel("RSI 14 threshold");
  await expect(threshold).toBeVisible();
  await threshold.press("Enter");

  await expect(
    table.getByRole("columnheader", { name: /RSI 14/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "View Unsaved screen" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Save view" }).click();
  const saveDialog = page.getByRole("dialog", { name: "Save view" });
  await saveDialog.getByLabel("Name").fill(SAVED_VIEW);
  await saveDialog.getByRole("button", { name: "Save view" }).click();
  await expect(saveDialog).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: `View ${SAVED_VIEW}` }),
  ).toBeVisible();

  await page.goto("/screener");
  await expect(
    page.getByRole("button", { name: "View Default screen" }),
  ).toBeVisible();
  await expect(table.getByRole("columnheader", { name: /RSI 14/ })).toHaveCount(
    0,
  );

  await page.getByRole("button", { name: "View Default screen" }).click();
  await page.getByRole("menuitemradio", { name: SAVED_VIEW }).click();
  await expect(
    table.getByRole("columnheader", { name: /RSI 14/ }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: `View ${SAVED_VIEW}` }),
  ).toBeVisible();

  await page.getByRole("button", { name: `View ${SAVED_VIEW}` }).click();
  await page.getByRole("menuitem", { name: "Manage views" }).click();
  const manageDialog = page.getByRole("dialog", { name: "Manage views" });
  await manageDialog
    .getByRole("button", { name: `Remove ${SAVED_VIEW}` })
    .click();
  await expect(
    manageDialog.getByText(
      "No views saved yet. Save the current screen to come back to it.",
    ),
  ).toBeVisible();
  await manageDialog.getByRole("button", { name: "Done" }).click();
  await expect(
    page.getByRole("button", { name: "View Unsaved screen" }),
  ).toBeVisible();
});

test("an instrument joins the watchlist with an alert, shows on the dashboard and leaves", async ({
  page,
}) => {
  await page.goto("/watchlist");
  await expect(page.getByText("No instruments in the watchlist")).toBeVisible();

  await page.getByRole("button", { name: "Add instrument" }).first().click();
  await page.getByLabel("Search instruments to add").fill("HDFC");
  await page.getByRole("button", { name: `Add ${HDFC_NAME}` }).click();
  await expect(page.getByText("In this list")).toBeVisible();
  await page.keyboard.press("Escape");

  const row = page
    .getByRole("link", { name: HDFC_NAME })
    .locator("xpath=ancestor::tr");
  await expect(row.getByText("No alert")).toBeVisible();

  await page.getByRole("button", { name: `Actions for ${HDFC_NAME}` }).click();
  await page.getByRole("menuitem", { name: "Edit alert" }).click();
  await page.getByLabel("Threshold").fill("2");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(row.getByText("Move beyond ±2.00%")).toBeVisible();
  await expect(row.getByText("Not yet judged")).toBeVisible();

  await page.getByRole("link", { name: "Dashboard" }).click();
  const cardTable = page.getByRole("table", { name: "Watchlist entries" });
  await expect(
    page.getByText(`Watchlist, 1 instrument. Changes against ${PREVIOUS_DAY}.`),
  ).toBeVisible();
  await expect(cardTable.getByRole("link", { name: HDFC_NAME })).toBeVisible();
  await expect(cardTable.getByText("Move beyond ±2.00%")).toBeVisible();
  await expect(cardTable.getByText("Not yet judged")).toBeVisible();

  await page.getByRole("link", { name: "Open watchlist" }).click();
  await page.getByRole("button", { name: `Actions for ${HDFC_NAME}` }).click();
  await page.getByRole("menuitem", { name: "Remove from list" }).click();
  await expect(page.getByText("No instruments in the watchlist")).toBeVisible();

  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page.getByText("No instruments in the watchlist")).toBeVisible();
});
