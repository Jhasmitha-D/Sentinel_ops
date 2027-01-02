import { track } from "@/lib/status";
import type * as T from "@/types/api";

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, detail: string) { super(detail); }
}

type Area = "organisation" | "platform";
let onSignedOut: (area: Area) => void = () => {};
/** The app shell sets what happens when a session has ended. */
export function setSignedOutHandler(handler: (area: Area) => void) { onSignedOut = handler; }

function csrfToken() {
  return document.cookie.split("; ").find((c) => c.startsWith("csrf_token="))?.slice("csrf_token=".length) ?? "";
}

async function send(path: string, method: string, body?: unknown) {
  // The server's first response of any kind sets the cookie, so a change with no cookie yet asks for one.
  if (method !== "GET" && !csrfToken()) await (await track(() => fetch(`${API_URL}/health`, { credentials: "include", cache: "no-store" }))).text(); // Read to the end, or the connection stays open.
  const headers: Record<string, string> = {};
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = decodeURIComponent(csrfToken());
  return track(() => fetch(`${API_URL}${path}`, {
    method, headers, credentials: "include", cache: "no-store",
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  }));
}

// Requests that fail together share one refresh, because a refresh may replace the session cookie.
let refreshing: Promise<boolean> | null = null;
function refreshSession() {
  refreshing ??= send("/api/auth/refresh", "POST").then((r) => r.ok, () => false).finally(() => { refreshing = null; });
  return refreshing;
}

async function call(path: string, method = "GET", body?: unknown, signingIn = false): Promise<Response> {
  let res = await send(path, method, body);
  if (res.status === 401 && !signingIn) {
    const area = path.startsWith("/api/platform") ? "platform" : "organisation";
    if (area === "organisation" && (await refreshSession())) res = await send(path, method, body);
    if (res.status === 401) onSignedOut(area);
  }
  if (res.ok) return res;
  const data = (await res.json().catch(() => null)) as { detail?: unknown } | null;
  throw new ApiError(res.status, typeof data?.detail === "string" ? data.detail : "");
}

async function json<R>(path: string, method = "GET", body?: unknown, signingIn = false): Promise<R> {
  const res = await call(path, method, body, signingIn);
  return (res.status === 204 ? undefined : await res.json()) as R;
}

function query(filters: object) {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => { if (value !== undefined && value !== "") params.set(key, String(value)); });
  const text = params.toString();
  return text ? `?${text}` : "";
}

const form = (values: Record<string, string | File | null>) => {
  const data = new FormData();
  Object.entries(values).forEach(([key, value]) => { if (value !== null) data.set(key, value); });
  return data;
};

async function download(path: string, fallbackName: string) {
  const res = await call(path);
  const name = /filename="?([^";]+)/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const link = Object.assign(document.createElement("a"), { href: url, download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Calls onEvent for each complete event, however the network splits them. */
export async function readEvents(body: ReadableStream<Uint8Array>, onEvent: (event: T.StreamEvent) => void) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    parts.filter((p) => p.startsWith("data: ")).forEach((p) => onEvent(JSON.parse(p.slice(6)) as T.StreamEvent));
    if (done) return;
  }
}

export const auth = {
  googleStartUrl: `${API_URL}/api/auth/google/start`,
  login: (body: T.LoginRequest) => json<T.LoginResult>("/api/auth/login", "POST", body, true),
  selectOrganisation: (challenge: string, tenant_id: string) => json<T.LoginResult>("/api/auth/select-organisation", "POST", { challenge, tenant_id }, true),
  googleCallback: (code: string, state: string) => json<T.LoginResult>(`/api/auth/google/callback${query({ code, state })}`, "GET", undefined, true),
  verifyMfa: (challenge: string, code: string) => json<T.LoginResult>("/api/auth/mfa/verify", "POST", { challenge, code }, true),
  startMfa: (challenge?: string) => json<T.MfaSetupStart>("/api/auth/mfa/setup", "POST", { challenge }, Boolean(challenge)),
  finishMfa: (code: string, challenge?: string) => json<T.MfaSetupDone>("/api/auth/mfa/setup", "POST", { challenge, code }, Boolean(challenge)),
  acceptInvite: (token: string, password: string) => json<T.Message>("/api/auth/invite/accept", "POST", { token, password }, true),
  forgot: (email: string) => json<T.Message>("/api/auth/forgot", "POST", { email }, true),
  reset: (token: string, password: string) => json<T.Message>("/api/auth/reset", "POST", { token, password }, true),
  me: () => json<T.Me>("/api/auth/me"),
  setLanguage: (language: T.Language) => json<T.Me>("/api/auth/me", "PATCH", { language }),
  logout: () => json<void>("/api/auth/logout", "POST"),
};

export const documents = {
  list: (filters: T.DocumentFilters) => json<T.DocumentItem[]>(`/api/documents${query(filters)}`),
  upload: (v: { title: string; category_id: string; access_level: string; department_id: string | null; file: File }) => json<T.UploadAccepted>("/api/documents/upload", "POST", form(v)),
  addVersion: (id: string, file: File) => json<T.UploadAccepted>(`/api/documents/${id}/versions`, "POST", form({ file })),
  versions: (id: string) => json<T.DocumentVersion[]>(`/api/documents/${id}/versions`),
  downloadVersion: (id: string, version: number) => download(`/api/documents/${id}/versions/${version}/file`, `document-v${version}`),
  archive: (id: string) => json<void>(`/api/documents/${id}?confirm=true`, "DELETE"),
  remove: (id: string) => json<void>(`/api/documents/${id}/permanent?confirm=true`, "DELETE"),
};

export const chat = {
  async stream(request: T.ChatRequest, onEvent: (event: T.StreamEvent) => void) {
    const res = await call("/api/chat/stream", "POST", request);
    if (!res.body) throw new ApiError(0, "");
    await readEvents(res.body, onEvent);
  },
  conversations: (page: T.Page) => json<T.Conversation[]>(`/api/chat/conversations${query(page)}`),
  conversation: (id: string) => json<T.ConversationDetail>(`/api/chat/conversations/${id}`),
  remove: (id: string) => json<void>(`/api/chat/conversations/${id}`, "DELETE"),
};

export const incidents = {
  list: (filters: T.Page & { status?: string; severity?: string }) => json<T.Incident[]>(`/api/incidents${query(filters)}`),
  setStatus: (id: string, status: T.IncidentStatus) => json<T.Incident>(`/api/incidents/${id}`, "PATCH", { status }),
  confirm: (id: string) => json<T.Incident>(`/api/incidents/${id}/confirm`, "POST"),
  cancel: (id: string) => json<void>(`/api/incidents/${id}/cancel`, "POST"),
};

export const audit = { logs: (filters: T.AuditFilters) => json<T.AuditLog[]>(`/api/audit/logs${query(filters)}`) };

const org = "/api/organisation";
export const organisation = {
  users: (page: T.Page) => json<T.OrgUser[]>(`${org}/users${query(page)}`),
  invite: (body: T.InviteRequest) => json<T.OrgUser>(`${org}/users`, "POST", body),
  updateUser: (id: string, body: { role?: T.Role; status?: "active" | "disabled" }) => json<T.OrgUser>(`${org}/users/${id}`, "PATCH", body),
  resetUser: (id: string) => json<T.Message>(`${org}/users/${id}/reset`, "POST"),
  setGrants: (id: string, body: T.Grants) => json<T.OrgUser>(`${org}/users/${id}/grants`, "PUT", body),
  departments: () => json<T.IdName[]>(`${org}/departments?limit=200`),
  addDepartment: (name: string) => json<T.IdName>(`${org}/departments`, "POST", { name }),
  renameDepartment: (id: string, name: string) => json<T.IdName>(`${org}/departments/${id}`, "PATCH", { name }),
  removeDepartment: (id: string) => json<void>(`${org}/departments/${id}`, "DELETE"),
  categories: () => json<T.Category[]>(`${org}/categories?limit=200`),
  addCategory: (body: Omit<T.Category, "id">) => json<T.Category>(`${org}/categories`, "POST", body),
  updateCategory: (id: string, body: Omit<T.Category, "id">) => json<T.Category>(`${org}/categories/${id}`, "PATCH", body),
  removeCategory: (id: string) => json<void>(`${org}/categories/${id}`, "DELETE"),
  contacts: (page: T.Page) => json<T.ApprovedContact[]>(`${org}/approved-contacts${query(page)}`),
  addContact: (body: T.ApprovedContactInput) => json<T.ApprovedContact>(`${org}/approved-contacts`, "POST", body),
  removeContact: (id: string) => json<void>(`${org}/approved-contacts/${id}`, "DELETE"),
  settings: () => json<T.OrgSettings>(`${org}/settings`),
  saveSettings: (body: T.SettingsPatch) => json<T.OrgSettings>(`${org}/settings`, "PATCH", body),
  spend: () => json<T.OrgSpend>(`${org}/spend`),
  accessRequests: (page: T.Page) => json<T.AccessRequest[]>(`${org}/access-requests${query(page)}`),
  decideAccess: (id: string, body: T.AccessDecision) => json<T.AccessRequest>(`${org}/access-requests/${id}`, "POST", body),
  downloadExport: () => download(`${org}/export`, "export.zip"),
};

const plat = "/api/platform";
export const platform = {
  login: (email: string, password: string) => json<T.PlatformLoginResult>(`${plat}/auth/login`, "POST", { email, password }, true),
  verifyMfa: (challenge: string, code: string) => json<T.PlatformLoginResult>(`${plat}/auth/mfa/verify`, "POST", { challenge, code }, true),
  startMfa: (challenge?: string) => json<T.MfaSetupStart>(`${plat}/auth/mfa/setup`, "POST", { challenge }, true),
  finishMfa: (code: string, challenge?: string) => json<T.MfaSetupDone>(`${plat}/auth/mfa/setup`, "POST", { challenge, code }, true),
  me: () => json<T.PlatformMe>(`${plat}/auth/me`),
  logout: () => json<void>(`${plat}/auth/logout`, "POST"),
  organisations: (page: T.Page) => json<T.Organisation[]>(`${plat}/organisations${query(page)}`),
  createOrganisation: (body: T.OrganisationCreate) => json<T.Organisation>(`${plat}/organisations`, "POST", body),
  updateOrganisation: (id: string, body: { name?: string; status?: "active" | "suspended"; contract_terms?: string }) => json<T.Organisation>(`${plat}/organisations/${id}`, "PATCH", body),
  offboard: (id: string, body: T.OffboardRequest) => json<T.Organisation>(`${plat}/organisations/${id}/offboard`, "POST", body),
  users: (id: string) => json<T.OrganisationUsers>(`${plat}/organisations/${id}/users`),
  setGrants: (id: string, userId: string, body: T.Grants) => json<T.OrgUser>(`${plat}/organisations/${id}/users/${userId}/grants`, "PUT", body),
  setCap: (monthly_usd: number) => json<unknown>(`${plat}/cap`, "PUT", { monthly_usd }),
  usage: () => json<T.PlatformUsage>(`${plat}/usage`),
  accessRequests: (page: T.Page) => json<T.AccessRequest[]>(`${plat}/access-requests${query(page)}`),
  requestAccess: (tenant_id: string, reason: string) => json<T.AccessRequest>(`${plat}/access-requests`, "POST", { tenant_id, reason }),
  documents: (id: string, page: T.Page) => json<T.DocumentItem[]>(`${plat}/organisations/${id}/documents${query(page)}`),
  conversations: (id: string, page: T.Page) => json<T.PlatformConversation[]>(`${plat}/organisations/${id}/conversations${query(page)}`),
};
