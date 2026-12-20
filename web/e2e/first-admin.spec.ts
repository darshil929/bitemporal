import { randomUUID } from "node:crypto";

import { SIGNED_IN } from "../playwright.config";
import { expect, test } from "./flow";

const ADMIN = { name: "Asha Rao", username: "asha", password: randomUUID() };

test.use({ provokedErrors: [/status of 401/] });

test("the first admin is created, signs out and signs in again", async ({
  page,
}) => {
  // With no admin yet, any page leads to the setup.
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Create the first admin" }),
  ).toBeVisible();
  await page.getByLabel("Display name").fill(ADMIN.name);
  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password", { exact: true }).fill(ADMIN.password);
  await page.getByLabel("Password again").fill(ADMIN.password);
  await page.getByRole("button", { name: "Create admin and continue" }).click();

  // The dataset's figures are published, so there is no history left to load.
  await expect(page.getByRole("heading", { name: "Market" })).toBeVisible();

  await page.getByRole("button", { name: ADMIN.name }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page.getByText("Signed out.")).toBeVisible();

  await page.getByLabel("Username").fill(ADMIN.username);
  await page.getByLabel("Password", { exact: true }).fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(
    page.getByText("The username or password is not right"),
  ).toBeVisible();

  await page.getByLabel("Password", { exact: true }).fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Market" })).toBeVisible();

  // The other flows start signed in as this admin.
  await page.context().storageState({ path: SIGNED_IN });
});
