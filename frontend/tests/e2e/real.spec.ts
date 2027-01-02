import { createHmac } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { API, REAL } from "./support.ts";

// The demo organisation of backend/scripts/seed.py on the running application, with the offline AI answers.
test.skip(!REAL, "Set E2E_BASE_URL to run these against the real application.");

const word = `heron${Date.now().toString(36)}`;
const menu = (page: Page) => page.getByRole("navigation", { name: "Main menu" }).getByRole("link");

async function signIn(page: Page, email: string) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("demo-password-2027");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await page.waitForLoadState("networkidle"); // Leaving while the dashboard loads would cut its requests off.
  await page.goto("/workspace");
}
async function ask(page: Page, text: string) {
  await page.getByRole("textbox").fill(text);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("answer").last()).toBeVisible();
}
function totp(secret: string) {
  const bits = [...secret.replace(/=+$/, "")].map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000)));
  const hash = createHmac("sha1", key).update(counter).digest();
  return String((hash.readUInt32BE(hash[19] & 15) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

test("Organisation-wide Admin: completes the setup and publishes a document", async ({ page }) => {
  await signIn(page, "admin@acme.example");
  await page.goto("/organisation/settings");
  await page.getByLabel("Paid: OpenAI").check();
  const change = page.getByRole("button", { name: "Change AI mode" });
  if (await change.isEnabled()) { // On a second run the mode is already set.
    await change.click();
    await page.getByRole("dialog").getByRole("button", { name: "Change AI mode" }).click();
  }
  await expect(page.getByText("Setup is complete. AI is available.")).toBeVisible();
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload a document" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Title").fill(`Notes ${word}`);
  await dialog.getByLabel("Category").selectOption("HR");
  await dialog.getByLabel("Department").selectOption("Whole organisation");
  await dialog.getByLabel("File").setInputFiles({ name: "notes.md", mimeType: "text/markdown", buffer: Buffer.from(`The ${word} allowance is nine days.`) });
  await dialog.getByRole("button", { name: "Upload a document" }).click();
  await expect(page.getByRole("row", { name: new RegExp(word) })).toContainText("Ready", { timeout: 20_000 });
});

test("Viewer: gets an answer with its source", async ({ page }) => {
  await signIn(page, "viewer@acme.example");
  await expect(menu(page)).toHaveText(["Dashboard", "Workspace", "Documents", "Account"]);
  await ask(page, `What is the ${word} allowance?`);
  await expect(page.getByTestId("answer")).toContainText("nine days");
  await expect(page.getByText(`Notes ${word}, version 1`)).toBeVisible();
});

test("Analyst: confirms an incident and reads the audit log", async ({ page }) => {
  await signIn(page, "analyst@acme.example");
  await ask(page, `I want to report a phishing email about ${word}`);
  await page.getByRole("button", { name: /Confirm and alert/ }).click();
  await expect(page.getByText(/The incident is reported/)).toBeVisible();
  await page.getByRole("link", { name: "Incidents" }).click();
  await expect(page.getByRole("cell", { name: new RegExp(word) })).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByText("REQUEST_COMPLETED").first()).toBeVisible();
});

test("Department Admin: sees only the department's actions", async ({ page }) => {
  await signIn(page, "hr-admin@acme.example");
  await expect(menu(page)).toHaveText(["Dashboard", "Workspace", "Documents", "Incidents", "Audit log", "Account"]);
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByRole("row", { name: new RegExp(word) })).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete permanently" })).toHaveCount(0);
});

test("Platform admin: signs in with a code and needs approval for content", async ({ page }) => {
  await page.goto("/platform/login");
  await page.getByLabel("Email").fill("platform@example.com");
  await page.getByLabel("Password").fill("local-platform-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  // The key is shown once, so it is kept for the next run on the same database.
  const file = join(tmpdir(), "sentinelops-e2e-platform-key");
  await expect(page.getByLabel("Code")).toBeVisible();
  const setup = await page.getByText("Set up two-step sign-in").isVisible();
  if (setup) {
    const key = page.locator("code");
    await expect(key).toBeVisible();
    writeFileSync(file, await key.innerText(), { mode: 0o600 });
  }
  test.skip(!existsSync(file), "The platform admin's authenticator was set up by someone else.");
  await page.getByLabel("Code").fill(totp(readFileSync(file, "utf8")));
  await page.getByRole("button", { name: "Continue" }).click();
  if (setup) await page.getByRole("button", { name: "I have saved these codes" }).click();
  await page.getByRole("row", { name: /Acme Demo/ }).getByRole("link", { name: "Open" }).click();
  await expect(page.getByRole("row", { name: /viewer@acme.example/ })).toBeVisible();
  await page.getByRole("button", { name: "Show content" }).click();
  await expect(page.getByText(/No approved access at the moment/)).toBeVisible();
  await page.getByRole("link", { name: "Usage and cap" }).click();
  await expect(page.getByText("Organisation cap")).toBeVisible();
});

test("No session token is in a response body or in browser storage", async ({ page, context }) => {
  const bodies: Promise<string>[] = [];
  page.on("response", (res) => { if (res.url().startsWith(`${API}/api`)) bodies.push(res.text().catch(() => "")); });
  await signIn(page, "viewer@acme.example");
  await ask(page, "What is the leave policy?");
  const session = (await context.cookies()).filter((c) => c.name.startsWith("sentinel_"));
  expect(session.length).toBe(2);
  expect(session.every((c) => c.httpOnly)).toBe(true);
  const visible = (await Promise.all(bodies)).join() + (await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie])));
  session.forEach((c) => expect(visible).not.toContain(c.value));
});

for (const [name, code] of [["हिन्दी", "hi"], ["தமிழ்", "ta"], ["English", "en"]]) {
  test(`Every page opens in ${name}`, async ({ page }) => {
    const failed: string[] = [];
    page.on("response", (res) => { if (res.status() >= 400 && res.url().startsWith(API)) failed.push(`${res.status()} ${res.url()}`); });
    await page.goto("/login");
    await page.getByLabel("Email").or(page.locator("input[type=email]")).first().fill("admin@acme.example");
    await page.locator("input[type=password]").fill("demo-password-2027");
    await page.locator("button.btn-primary").click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.waitForLoadState("networkidle"); // Leaving while the dashboard loads would cut its requests off.
    await page.goto("/workspace");
    await page.locator("aside select").selectOption(name);
    await ask(page, word);
    for (const path of ["/dashboard", "/documents", "/incidents", "/security", "/account", ...["users", "departments", "categories", "contacts", "settings", "usage", "access-requests", "export"].map((p) => `/organisation/${p}`)]) {
      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("lang", code);
      await expect(page.locator("[role=alert]:not(#__next-route-announcer__)")).toHaveCount(0);
    }
    expect(failed.filter((f) => !f.endsWith("/api/auth/me") && !f.endsWith("/refresh"))).toEqual([]);
  });
}
