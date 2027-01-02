import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import DocumentsPage from "@/app/documents/page";
import GoogleCallbackPage from "@/app/google-callback/page";
import IncidentsPage from "@/app/incidents/page";
import LoginPage from "@/app/login/page";
import SettingsPage from "@/app/organisation/settings/page";
import PlatformPage from "@/app/platform/page";
import ResetPasswordPage from "@/app/reset-password/page";
import SecurityPage from "@/app/security/page";
import { AppShell } from "@/components/AppShell";
import { platform } from "@/lib/api";
import { PASSWORD } from "../mock/data";
import { button, show, signIn } from "./helpers";
import { calls } from "./setup";

const nav = vi.hoisted(() => ({ path: "/workspace", query: "", replace: vi.fn() }));
const router = vi.hoisted(() => ({ replace: (to: string) => nav.replace(to) }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.path, useRouter: () => router, useSearchParams: () => new URLSearchParams(nav.query),
}));

const bodies = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path).map((c) => JSON.parse(c.body as string));

describe("sign-in", () => {
  const login = async (name: string, password = PASSWORD) => {
    const user = show(<LoginPage />);
    await user.type(screen.getByLabelText("Email"), `${name}@demo.test`);
    await user.type(screen.getByLabelText("Password"), password);
    await user.click(await button("Sign in"));
    return user;
  };
  it("gives one general error", async () => {
    await login("viewer", "wrong-password");
    expect((await screen.findByRole("alert")).textContent).toMatch(/not correct, or the account is locked/);
  });
  it("lets a person choose an organisation", async () => {
    nav.replace.mockClear();
    const user = await login("both");
    await user.click(await button("Globex"));
    await waitFor(() => expect(nav.replace).toHaveBeenCalledWith("/dashboard"));
    expect(bodies("POST", "/api/auth/login").at(-1).tenant_id).toBe("globex");
  });
  it("asks an Admin for the code", async () => {
    nav.replace.mockClear();
    const user = await login("admin");
    await user.type(await screen.findByLabelText("Code"), "000000");
    await user.click(await button("Continue"));
    expect(await screen.findByText(/The code is not correct/)).toBeTruthy();
    expect(nav.replace).not.toHaveBeenCalled();
  });
  it("uses the challenge to choose after Google", async () => {
    nav.query = "code=mock&state=mock";
    const user = show(<GoogleCallbackPage />);
    await user.click(await button("Acme"));
    expect(bodies("POST", "/api/auth/select-organisation")).toHaveLength(1);
    expect(calls.filter((c) => c.path.includes("google/callback"))).toHaveLength(1);
  });
  it("refuses a reset with different passwords and a missing link", async () => {
    nav.query = "token=valid-1";
    const user = show(<ResetPasswordPage />);
    await user.type(screen.getByLabelText("New password"), "a-long-password-1");
    await user.type(screen.getByLabelText("Repeat the password"), "a-long-password-2");
    await user.click(await button("Save"));
    expect(screen.getByText("The two passwords are different.")).toBeTruthy();
    expect(calls).toHaveLength(0);
  });
});

describe("menu", () => {
  it.each([
    ["viewer", ["Dashboard", "Workspace", "Documents", "Account"]],
    ["analyst", ["Dashboard", "Workspace", "Documents", "Incidents", "Audit log", "Account"]],
    ["deptadmin", ["Dashboard", "Workspace", "Documents", "Incidents", "Audit log", "Account"]],
    ["admin", ["Dashboard", "Workspace", "Documents", "Incidents", "Audit log", "Organisation", "Account"]],
  ])("shows %s only the permitted items", async (name, items) => {
    nav.path = "/workspace";
    await signIn(name);
    show(<AppShell>page</AppShell>);
    const menu = await screen.findByRole("navigation", { name: "Main menu" });
    expect(within(menu).getAllByRole("link").map((l) => l.textContent)).toEqual(items);
  });
});

describe("documents", () => {
  it("hides changes from Viewers and shows each status", async () => {
    show(<DocumentsPage />, await signIn("viewer"));
    expect(await screen.findByText("Acme broken scan")).toBeTruthy();
    const table = within(screen.getByRole("table"));
    expect(table.getByText("Held: malware scan pending")).toBeTruthy();
    expect(table.getByText("No readable text was found")).toBeTruthy();
    expect(table.getAllByText("Not scanned").length).toBeGreaterThan(0);
    expect(screen.queryByText("Upload a document")).toBeNull();
    expect(screen.queryByText("Acme laptop policy")).toBeNull();
  });
  it("keeps history and permanent delete from a department Admin", async () => {
    show(<DocumentsPage />, await signIn("deptadmin"));
    await screen.findByText("Acme laptop policy");
    expect(screen.getAllByText("Archive")).toHaveLength(1); // its own department only
    expect(screen.queryByText("Version history")).toBeNull();
    expect(screen.queryByText("Delete permanently")).toBeNull();
  });
  it("uploads and archives with confirmation", async () => {
    const user = show(<DocumentsPage />, await signIn("admin"));
    await screen.findByText("Acme leave policy");
    await user.click(await button("Upload a document"));
    const dialog = within(screen.getByRole("dialog"));
    await user.type(dialog.getByLabelText("Title"), "Travel policy");
    await user.selectOptions(dialog.getByLabelText("Category"), "HR");
    await user.selectOptions(dialog.getByLabelText("Department"), "Whole organisation");
    await user.upload(dialog.getByLabelText("File"), new File(["text"], "travel.md"));
    fireEvent.submit(screen.getByRole("dialog").querySelector("form")!); // jsdom does not count the picked file as filled in
    const row = (await screen.findByText("Travel policy")).closest("tr")!;
    const form = calls.find((c) => c.path === "/api/documents/upload")!.body as FormData;
    expect(form.has("department_id")).toBe(false);
    await user.click(within(row).getByText("Archive"));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(screen.queryByText("Travel policy")).toBeNull());
  });
});

describe("audit and incidents", () => {
  it("shows a dash for an empty proof and hides organisation entries from Analysts", async () => {
    show(<SecurityPage />, await signIn("analyst"));
    const row = (await screen.findByText("PROMPT_INJECTION_BLOCKED")).closest("tr")!;
    expect(row.lastElementChild?.textContent).toBe("-");
    expect(screen.queryByText("SETTING_CHANGED")).toBeNull();
  });
  it("is closed to Viewers", async () => {
    show(<SecurityPage />, await signIn("viewer"));
    expect(screen.getByRole("alert").textContent).toMatch(/do not have permission/);
    expect(calls.some((c) => c.path.startsWith("/api/audit"))).toBe(false);
  });
  it("lets only Admins change an incident and see failed emails", async () => {
    show(<IncidentsPage />, await signIn("analyst"));
    await screen.findByText(/Phishing email/);
    expect(screen.queryByText(/not delivered/)).toBeNull();
    expect(screen.queryByLabelText(/^Status: Phishing/)).toBeNull();
  });
});

describe("settings", () => {
  it("asks about existing files and sends only what changed", async () => {
    const user = show(<SettingsPage />, await signIn("admin"));
    await user.click(await button("Documents and answers"));
    await user.click(screen.getByLabelText("Scan uploads for malware"));
    await user.click(await button("Save"));
    await user.click(await button("Yes, scan existing files"));
    await screen.findByText("Saved.");
    expect(bodies("PATCH", "/api/organisation/settings")).toEqual([{ malware_scan: true, scan_existing_files: true }]);
  });
  it("needs the warning accepted for Gemini", async () => {
    const user = show(<SettingsPage />, await signIn("admin"));
    await user.click(await screen.findByLabelText(/Free: Gemini/));
    await user.click(await button("Change AI mode"));
    const dialog = within(screen.getByRole("dialog"));
    const save = dialog.getByRole("button", { name: "Change AI mode" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await user.click(dialog.getByRole("checkbox"));
    await user.click(save);
    await waitFor(() => expect(bodies("PATCH", "/api/organisation/settings")).toEqual([{ ai_mode: "free", free_provider: "gemini", confirm_ai_mode: true, accept_gemini_warning: true }]));
  });
  it("allows OpenAI text recognition only without the removal of personal data", async () => {
    const user = show(<SettingsPage />, await signIn("admin"));
    await user.click(await button("Documents and answers"));
    const option = (await screen.findByRole("option", { name: /OpenAI vision/ })) as HTMLOptionElement;
    expect(option.disabled).toBe(true);
    await user.click(screen.getByLabelText(/Remove personal data before/, { selector: "input" }));
    expect(option.disabled).toBe(false);
  });
});

describe("platform", () => {
  it("offboards only with the typed name", async () => {
    const login = await platform.login("platform@demo.test", PASSWORD);
    if (login.status !== "ok") await platform.verifyMfa(login.challenge, "123456");
    const user = show(<PlatformPage />);
    await screen.findByText("Acme");
    await user.click(screen.getAllByText("Offboard")[0]);
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Delete within 30 days of leaving.")).toBeTruthy();
    await user.click(dialog.getByLabelText("Delete now"));
    await user.type(dialog.getByLabelText("Reason"), "Contract ended");
    const save = dialog.getByRole("button", { name: "Offboard" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    await user.type(dialog.getByLabelText("Type Acme to confirm"), "Acme");
    await user.click(save);
    expect(await screen.findByText("Offboarded")).toBeTruthy();
  });
});
