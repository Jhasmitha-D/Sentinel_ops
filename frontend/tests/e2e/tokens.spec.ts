import { expect, test } from "@playwright/test";
import { post, REAL, signIn } from "./support.ts";

test.skip(REAL, "real.spec.ts checks the same with the real API.");

test("No session token is in a response body or in browser storage", async ({ page, context }) => {
  await post(page, "/__test/reset");
  const bodies: Promise<string>[] = [];
  page.on("response", (res) => { if (res.url().includes(":8000/api")) bodies.push(res.text().catch(() => "")); });
  await signIn(page, "viewer");
  await page.getByRole("textbox").fill("leave");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("answer")).toBeVisible();
  const session = (await context.cookies()).filter((c) => c.name.startsWith("sentinel_"));
  expect(session.length).toBeGreaterThan(0);
  expect(session.every((c) => c.httpOnly)).toBe(true);
  const visible = (await Promise.all(bodies)).join() + (await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie])));
  session.forEach((c) => expect(visible).not.toContain(c.value));
});
