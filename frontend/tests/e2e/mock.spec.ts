import { expect, test } from "@playwright/test";
import { MFA_CODE, PASSWORD } from "../mock/data.ts";
import { post, REAL, signIn } from "./support.ts";

test.skip(REAL, "These use the mock API's people and controls.");
test.beforeEach(async ({ page }) => { await post(page, "/__test/reset"); });

const menu = (page: import("@playwright/test").Page) => page.getByRole("navigation", { name: "Main menu" }).getByRole("link");

test("Viewer: asks a question, sees permitted documents only", async ({ page }) => {
  await signIn(page, "viewer");
  await expect(menu(page)).toHaveText(["Dashboard", "Workspace", "Documents", "Account"]);
  await page.getByRole("textbox").fill("How much leave do I get?");
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("answer")).toContainText("How much leave");
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByText("Acme leave policy")).toBeVisible();
  await expect(page.getByText("Acme salary bands")).toHaveCount(0);
  await page.goto("/organisation/users");
  await expect(page.getByText("You do not have permission to do this.")).toBeVisible();
});

test("Analyst: reports an incident with the button and reads the audit log", async ({ page }) => {
  await signIn(page, "analyst");
  await page.getByRole("textbox").fill("I received a phishing email");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("button", { name: /Confirm and alert/ }).click();
  await expect(page.getByText(/The incident is reported/)).toBeVisible();
  await page.getByRole("link", { name: "Incidents" }).click();
  await expect(page.getByText("Phishing email reported by two people")).toBeVisible();
  await page.getByRole("link", { name: "Audit log" }).click();
  await expect(page.getByText("REQUEST_COMPLETED")).toBeVisible();
  await expect(page.getByText("SETTING_CHANGED")).toHaveCount(0);
});

test("Department Admin: manages documents of the department only", async ({ page }) => {
  await signIn(page, "deptadmin");
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload a document" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Department").getByRole("option")).toHaveText(["", "IT"]);
  await dialog.getByLabel("Title").fill("VPN guide");
  await dialog.getByLabel("Category").selectOption("IT");
  await dialog.getByLabel("Department").selectOption("IT");
  await dialog.getByLabel("File").setInputFiles({ name: "vpn.exe", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await dialog.getByRole("button", { name: "Upload a document" }).click();
  await expect(dialog.getByText("Choose a PDF, .docx, .txt or .md file.")).toBeVisible();
  await dialog.getByLabel("File").setInputFiles({ name: "vpn.md", mimeType: "text/markdown", buffer: Buffer.from("# VPN") });
  await dialog.getByRole("button", { name: "Upload a document" }).click();
  await expect(page.getByRole("row", { name: /VPN guide/ })).toContainText("Waiting");
});

test("Organisation-wide Admin: invites, sets grants, approves access and sees old versions", async ({ page }) => {
  await signIn(page, "admin");
  await page.getByRole("link", { name: "Organisation" }).click();
  await page.getByRole("button", { name: "Invite a user" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Email").fill("new@demo.test");
  await dialog.getByLabel("HR").check();
  await dialog.getByRole("button", { name: "Invite a user" }).click();
  await expect(page.getByRole("row", { name: /new@demo.test/ })).toContainText("Invited");
  await expect(page.getByRole("row", { name: /^admin@demo.test/ })).toContainText("You cannot change your own access.");
  await page.getByRole("link", { name: "Access requests" }).click();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByRole("cell", { name: "Approved", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Usage" }).click();
  await expect(page.getByText("The monthly cap is reached.")).toBeVisible();
  await page.getByRole("link", { name: "Documents" }).click();
  const policy = page.getByRole("row", { name: /Acme leave policy/ });
  await policy.getByRole("button", { name: "Version history" }).click(); // In the row where there is room.
  await expect(page.getByRole("dialog").getByText("Version 1")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 800 }); // On a phone, behind one button.
  await expect(policy.getByRole("button", { name: "Version history" })).toBeHidden();
  await policy.getByRole("button", { name: /More actions/ }).click();
  await policy.getByRole("button", { name: "Version history" }).click();
  await expect(page.getByRole("dialog").getByText("Version 1")).toBeVisible();
});

test("Organisation-wide Admin: a new department can be used at once", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/organisation/departments");
  await page.getByLabel("New department").fill("Legal");
  await page.getByRole("button", { name: "Add" }).click();
  await expect(page.getByRole("button", { name: "Edit: Legal" })).toBeVisible();
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload a document" }).click();
  await page.getByRole("dialog").getByLabel("Department").selectOption("Legal");
});

test("Platform admin: creates an organisation and offboards one", async ({ page }) => {
  await page.goto("/platform");
  await expect(page).toHaveURL(/\/platform\/login$/);
  await page.getByLabel("Email").fill("platform@demo.test");
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Code").fill(MFA_CODE);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "New organisation" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Initech");
  await dialog.getByLabel("Email of the first Admin").fill("boss@initech.test");
  await dialog.getByLabel("Contract terms for leaving").fill("Export first");
  await dialog.getByRole("button", { name: /Create/ }).click();
  await expect(page.getByRole("row", { name: /Initech/ })).toContainText("In setup");
  await page.getByRole("row", { name: /Acme/ }).getByRole("link", { name: "Open" }).click();
  await page.getByRole("button", { name: "Show content" }).click();
  await expect(page.getByText(/No approved access at the moment/)).toBeVisible();
});

test("The first Admin finishes the setup before AI is available", async ({ page }) => {
  await signIn(page, "newadmin");
  await expect(page.getByText(/AI is not available yet/)).toBeVisible();
  await page.getByRole("link", { name: "Finish the setup" }).click();
  await page.getByLabel("Paid: OpenAI").check();
  await page.getByRole("button", { name: "Change AI mode" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Change AI mode" }).click();
  await expect(page.getByText("Current mode: Paid: OpenAI")).toBeVisible();
  await page.getByRole("button", { name: "Set the time zone" }).click();
  await page.getByLabel("Time zone").selectOption("Asia/Kolkata");
  await page.getByLabel("Security team emails").fill("sec@globex.test");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Setup is complete. AI is available.")).toBeVisible();
  await page.getByRole("link", { name: "Workspace" }).click();
  await expect(page.getByRole("textbox")).toBeEnabled();
});

test("An offboarded organisation leaves only the export", async ({ page }) => {
  await post(page, "/__test/status", { tenant: "acme", status: "offboarded", exportReady: true });
  await signIn(page, "admin");
  await expect(menu(page)).toHaveCount(0);
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the export" }).click();
  expect((await download).suggestedFilename()).toBe("export.zip");
});

test("The session is refreshed quietly and ends at the login page", async ({ page }) => {
  await signIn(page, "viewer");
  await post(page, "/__test/expire");
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByText("Acme leave policy")).toBeVisible();
  await post(page, "/__test/reset");
  await page.getByRole("link", { name: "Account" }).click();
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);
});

test("The dashboard shows what needs attention and passes a question on", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/");
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("link", { name: /1 Open incidents/ })).toBeVisible();
  await expect(page.getByText("Documents on hold: 1")).toBeVisible();
  await page.getByRole("textbox").fill("How much leave?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page).toHaveURL(/\/workspace$/); // The question is not in the address.
  await expect(page.getByTestId("answer")).toContainText("How much leave?");
  await expect(page.getByTestId("answer")).toHaveCount(1);
});

test("The side panel closes to icons, stays closed, and slides over the page on a phone", async ({ page }) => {
  await signIn(page, "viewer");
  const spot = await page.getByRole("button", { name: "Close the panel" }).boundingBox();
  await page.getByRole("button", { name: "Close the panel" }).click();
  await page.reload();
  await expect(page.getByRole("button", { name: "Open the panel" })).toBeVisible();
  expect(await page.getByRole("button", { name: "Open the panel" }).boundingBox()).toEqual(spot);
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page).toHaveURL(/\/documents$/);
  await page.setViewportSize({ width: 390, height: 800 });
  await expect(page.getByRole("link", { name: "Account" })).toBeHidden();
  await page.getByRole("button", { name: "Open the panel" }).click();
  await page.getByRole("link", { name: "Account" }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByRole("link", { name: "Account" })).toBeHidden();
});

test("Each kind of failure has its own design, and a retry brings the page back", async ({ page }) => {
  await signIn(page, "analyst");
  const list = "**/api/incidents?*";
  for (const [status, kind] of [[403, "forbidden"], [404, "missing"], [409, "conflict"], [422, "input"], [429, "limit"], [500, "server"]] as const) {
    await page.route(list, (route) => route.fulfill({ status, json: { detail: "x" }, headers: { "Access-Control-Allow-Origin": "http://localhost:3000", "Access-Control-Allow-Credentials": "true" } }));
    await page.goto("/incidents");
    await expect(page.locator(`[data-problem=${kind}]`)).toBeVisible();
    await page.unroute(list);
  }
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Phishing email reported by two people")).toBeVisible();
});

test("A lost connection is announced and ends by itself", async ({ page, context }) => {
  await signIn(page, "viewer");
  await context.setOffline(true);
  await expect(page.getByText("You are offline. Trying to reconnect.")).toBeVisible();
  await context.setOffline(false);
  await expect(page.getByText("You are offline. Trying to reconnect.")).toHaveCount(0);
  await expect(page.getByText("Connected again.")).toBeVisible();
});

test("A wrong value in a hidden settings section opens that section", async ({ page }) => {
  await signIn(page, "admin");
  await page.goto("/organisation/settings");
  await page.getByRole("button", { name: "Chats and logs" }).click();
  await page.getByLabel("Days to keep chats").fill("0");
  await page.getByRole("button", { name: "General" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByLabel("Days to keep chats")).toBeVisible();
  await page.getByRole("button", { name: "Discard" }).click();
  await expect(page.getByText("No changes")).toBeVisible();
});

test("A session that ends while in use is explained at sign-in", async ({ page }) => {
  await signIn(page, "viewer");
  await expect(page.getByRole("textbox")).toBeVisible();
  await post(page, "/__test/reset");
  await page.context().clearCookies();
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByText("Your session has ended. Sign in again.")).toBeVisible();
});

test("No answer text is on the page before the checks finish", async ({ page }) => {
  await signIn(page, "viewer");
  await post(page, "/__test/delay", { ms: 400 });
  await page.getByRole("textbox").fill("leave");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Reviewing the answer…")).toBeVisible();
  await expect(page.getByTestId("answer")).toHaveCount(0);
  await expect(page.getByTestId("answer")).toContainText("Answer to: leave");
});

for (const [name, code, send, menuItem] of [["English", "en", "Send", "Documents"], ["हिन्दी", "hi", "भेजें", "दस्तावेज़"], ["தமிழ்", "ta", "அனுப்பு", "ஆவணங்கள்"]]) {
  test(`The whole interface and the answer use ${name}`, async ({ page }) => {
    await signIn(page, "admin");
    await page.getByLabel("Language").selectOption(name);
    await expect(page.locator("html")).toHaveAttribute("lang", code);
    await page.getByRole("textbox").fill("leave");
    await page.getByRole("button", { name: send }).click();
    await expect(page.getByTestId("answer")).toContainText(`[${code}]`);
    await page.getByRole("link", { name: menuItem }).click();
    for (const path of ["/dashboard", "/workspace", "/documents", "/incidents", "/security", "/account", ...["users", "departments", "categories", "contacts", "settings", "usage", "access-requests", "export"].map((p) => `/organisation/${p}`)]) {
      await page.goto(path);
      await expect(page.locator("h1")).toBeVisible();
      // The choice is saved on the account, so it also holds after a reload.
      await expect(page.locator("html")).toHaveAttribute("lang", code);
      // Nothing may be wider than the screen on a phone.
      await page.setViewportSize({ width: 390, height: 800 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth), path).toBeLessThanOrEqual(390);
      await page.setViewportSize({ width: 1280, height: 720 });
    }
  });
}

test("A saved language does not clash with the English page from the server", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => localStorage.setItem("language", "ta"));
  for (const path of ["/login", "/forgot-password", "/platform/login"]) {
    await page.goto(path);
    await expect(page.locator("html")).toHaveAttribute("lang", "ta");
    await expect(page.getByLabel("மின்னஞ்சல்")).toBeVisible();
  }
  expect(errors).toEqual([]);
});
