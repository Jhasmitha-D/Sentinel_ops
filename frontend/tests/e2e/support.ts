import { expect, type Page } from "@playwright/test";
import { MFA_CODE, PASSWORD } from "../mock/data.ts";

/** True when the tests run against the real application instead of the mock API. */
export const REAL = Boolean(process.env.E2E_BASE_URL);
export const API = "http://localhost:8000";

export async function signIn(page: Page, name: string, organisation?: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${name}@demo.test`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  if (organisation) await page.getByRole("button", { name: organisation }).click();
  if (["admin", "deptadmin"].includes(name)) {
    await page.getByLabel("Code").fill(MFA_CODE);
    await page.getByRole("button", { name: "Continue" }).click();
  }
  await expect(page).toHaveURL(/\/dashboard$/);
  await page.waitForLoadState("networkidle"); // Leaving while the dashboard loads would cut its requests off.
  await page.goto("/workspace");
}

export const post = (page: Page, path: string, data: unknown = {}) => page.request.post(`${API}${path}`, { data });
