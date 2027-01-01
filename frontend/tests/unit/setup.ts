import { File as NodeFile } from "node:buffer";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import { createMockApi } from "../mock/handler";

// jsdom has no modal dialogs.
HTMLDialogElement.prototype.showModal = function showModal() { this.open = true; };

export interface Call { method: string; path: string; headers: Headers; body: unknown }
export const calls: Call[] = [];
let handle = createMockApi();
const jar = new Map<string, string>();

/** jsdom's form data is unknown to Node's Request, so it is copied. */
async function nodeForm(form: FormData) {
  const copy = await new Response(new URLSearchParams()).formData();
  for (const [name, value] of form) {
    if (typeof value === "string") copy.append(name, value);
    else copy.append(name, new NodeFile([new Uint8Array(await value.arrayBuffer())], value.name) as unknown as Blob, value.name);
  }
  return copy;
}

/** The API as a browser sees it: HttpOnly cookies are sent, but only the others reach document.cookie. */
async function browserFetch(input: RequestInfo | URL, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  calls.push({ method: init.method ?? "GET", path: String(input).replace("http://localhost:8000", ""), headers: new Headers(headers), body: init.body });
  if (init.credentials === "include") headers.set("cookie", [...jar].map(([k, v]) => `${k}=${v}`).join("; "));
  const body = init.body instanceof FormData ? await nodeForm(init.body) : (init.body as string | undefined);
  const res = await handle(new Request(String(input), { method: init.method, headers, body }));
  res.headers.getSetCookie().forEach((cookie) => {
    const [name, value] = cookie.split(";")[0].split("=");
    jar.set(name, value);
    if (!/httponly/i.test(cookie)) document.cookie = cookie;
  });
  return res;
}

beforeEach(() => {
  calls.length = 0;
  jar.clear();
  handle = createMockApi();
  localStorage.clear();
  sessionStorage.clear();
  document.cookie = "csrf_token=; Max-Age=0; Path=/";
  vi.stubGlobal("fetch", browserFetch);
});
afterEach(cleanup);
