import { describe, expect, it, vi } from "vitest";
import { ApiError, auth, chat, documents, organisation, platform, readEvents, setSignedOutHandler } from "@/lib/api";
import type { StreamEvent } from "@/types/api";
import { PASSWORD } from "../mock/data";
import { signIn } from "./helpers";
import { calls } from "./setup";

const post = (path: string, body: unknown = {}) => fetch(`http://localhost:8000${path}`, { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" }, credentials: "include" });
const status = (promise: Promise<unknown>) => promise.then(() => 200, (e: ApiError) => e.status);

describe("sessions", () => {
  it("gets the cross-site cookie before the first change and sends it every time", async () => {
    await signIn("viewer");
    expect(calls[0].path).toBe("/health");
    const changes = calls.filter((c) => c.method !== "GET");
    expect(changes.length).toBeGreaterThan(0);
    changes.forEach((c) => expect(c.headers.get("X-CSRF-Token")).toBeTruthy());
  });
  it("never sends a bearer header or stores a session", async () => {
    await signIn("viewer");
    expect(calls.some((c) => c.headers.has("Authorization"))).toBe(false);
    expect(Object.keys(localStorage).concat(Object.keys(sessionStorage))).toEqual([]);
    expect(document.cookie).not.toMatch(/sentinel_/);
  });
  it("refreshes once for requests that fail together, then repeats them", async () => {
    await signIn("viewer");
    await post("/__test/expire");
    calls.length = 0;
    await Promise.all([auth.me(), documents.list({}), organisation.categories()]);
    expect(calls.filter((c) => c.path === "/api/auth/refresh")).toHaveLength(1);
    expect(calls).toHaveLength(7);
  });
  it("reports the end of a session when the refresh fails", async () => {
    const ended = vi.fn();
    setSignedOutHandler(ended);
    expect(await status(auth.me())).toBe(401);
    expect(await status(platform.me())).toBe(401);
    expect(ended.mock.calls).toEqual([["organisation"], ["platform"]]);
    expect(calls.filter((c) => c.path === "/api/auth/refresh")).toHaveLength(1);
  });
  it("does not refresh when the password is wrong", async () => {
    expect(await status(auth.login({ email: "viewer@demo.test", password: "wrong" }))).toBe(401);
    expect(calls.some((c) => c.path.includes("refresh"))).toBe(false);
  });
});

describe("error statuses", () => {
  it("keeps every status of the contract", async () => {
    await signIn("admin");
    expect(await status(organisation.saveSettings({ ocr_provider: "openai" }))).toBe(400);
    expect(await status(documents.versions("unknown"))).toBe(404);
    expect(await status(organisation.addDepartment("HR"))).toBe(409);
    const big = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "big.pdf");
    expect(await status(documents.upload({ title: "Big", category_id: "acme-cat-hr", access_level: "1", department_id: null, file: big }))).toBe(413);
    expect(await status(chat.stream({ message: "too fast", language: "en" }, () => {}))).toBe(429);
    await signIn("viewer");
    expect(await status(organisation.users({}))).toBe(403);
  });
  it("blocks a request without the cross-site header", async () => {
    expect((await post("/api/auth/login", { email: "viewer@demo.test", password: PASSWORD })).status).toBe(403);
  });
});

describe("event stream", () => {
  it("reads events that are split anywhere, also inside a Tamil letter", async () => {
    const event: StreamEvent = { type: "answer", content: "பதில்\n\nहिन्दी" };
    const bytes = new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`.repeat(2));
    const body = new ReadableStream<Uint8Array>({ start(c) { bytes.forEach((b) => c.enqueue(Uint8Array.of(b))); c.close(); } });
    const seen: StreamEvent[] = [];
    await readEvents(body, (e) => seen.push(e));
    expect(seen).toEqual([event, event]);
  });
});
