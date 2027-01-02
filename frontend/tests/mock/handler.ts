import type { ChatRequest, DocumentItem, Me, OffboardRequest, OrgUser, Role, StreamEvent } from "../../src/types/api.ts";
import { MFA_CODE, NOW, PASSWORD, seed, type Tenant } from "./data.ts";

// An in-memory version of the API in design section 24. Used by unit tests (as fetch) and by server.ts.
type Session = { tenant: string; user: string } | { platform: true };
type Body = Record<string, unknown>;

class HttpError extends Error {
  status: number;
  constructor(status: number, detail: string) { super(detail); this.status = status; }
}
const fail = (status: number, detail: string): never => { throw new HttpError(status, detail); };
const RANK: Record<Role, number> = { viewer: 1, analyst: 2, admin: 3 };

export function createMockApi() {
  let db = seed();
  let access = new Map<string, Session>();
  let refresh = new Map<string, Session>();
  let challenges = new Map<string, { email: string; tenant?: string; platform?: boolean }>();
  let platformRequests: Tenant["requests"] = [];
  let usedTokens = new Set<string>();
  let mfaReady = new Set<string>();
  let counter = 0;
  let chatDelay = 0;
  const id = () => `mock-${++counter}-${Math.random().toString(36).slice(2, 10)}`;

  const reset = () => {
    db = seed(); access = new Map(); refresh = new Map(); challenges = new Map(); usedTokens = new Set();
    mfaReady = new Set(["admin@demo.test", "deptadmin@demo.test"]);
    platformRequests = []; chatDelay = 0;
  };
  reset();

  const json = (data: unknown, status = 200, cookies: string[] = []) => {
    const headers = new Headers({ "Content-Type": "application/json" });
    cookies.forEach((c) => headers.append("Set-Cookie", c));
    return new Response(status === 204 ? null : JSON.stringify(data), { status, headers });
  };
  const signIn = (session: Session, data: unknown) => {
    const a = id(), r = id(), platform = "platform" in session;
    access.set(a, session); refresh.set(r, session);
    return json(data, 200, [
      `${platform ? "sentinel_platform" : "sentinel_access"}=${a}; Path=/; HttpOnly; SameSite=Lax`,
      ...(platform ? [] : [`sentinel_refresh=${r}; Path=/; HttpOnly; SameSite=Lax`]),
    ]);
  };
  const challenge = (data: { email: string; tenant?: string; platform?: boolean }) => {
    const c = id(); challenges.set(c, data); return c;
  };
  const takeChallenge = (value: unknown) => challenges.get(String(value)) ?? fail(401, "The sign-in attempt has expired");

  const enterTenant = (email: string, tenantId: string) => {
    const t = db.tenants[tenantId], user = t?.users.find((u) => u.email === email && u.status === "active");
    if (!t || !user) return fail(401, "Invalid credentials");
    const needsMfa = t.settings.mfa_policy === "everyone" || (t.settings.mfa_policy === "admins" && user.role === "admin");
    if (needsMfa) {
      const status = mfaReady.has(email) ? "mfa_required" : "mfa_setup_required";
      return json({ status, challenge: challenge({ email, tenant: tenantId }) });
    }
    return signIn({ tenant: tenantId, user: user.id }, { status: "ok", role: user.role, tenant_id: tenantId });
  };
  const chooseTenant = (email: string, tenantId?: string) => {
    const options = Object.values(db.tenants).filter((t) => t.users.some((u) => u.email === email && u.status === "active"));
    if (!options.length) return fail(401, "Invalid credentials");
    if (!tenantId && options.length > 1) {
      return json({
        status: "choose_organisation", challenge: challenge({ email }),
        organisations: options.map((t) => ({ tenant_id: t.org.id, name: t.org.name })),
      });
    }
    return enterTenant(email, tenantId ?? options[0].org.id);
  };

  async function route(req: Request): Promise<Response> {
    const url = new URL(req.url), path = url.pathname, method = req.method, q = url.searchParams;
    const cookies = Object.fromEntries((req.headers.get("cookie") ?? "").split("; ").filter(Boolean).map((c) => {
      const at = c.indexOf("="); return [c.slice(0, at), c.slice(at + 1)];
    }));
    const form = req.headers.get("content-type")?.includes("multipart/form-data") ? await req.formData() : null;
    const body: Body = method === "GET" || form ? {} : await req.json().catch(() => ({}));
    const is = (m: string, pattern: string) => {
      if (m !== method) return null;
      const match = new RegExp(`^${pattern.replace(/:\w+/g, "([^/]+)")}$`).exec(path);
      return match ? match.slice(1).map(decodeURIComponent) : null;
    };
    const page = <T,>(list: T[]) => {
      const offset = Number(q.get("offset") ?? 0), limit = Math.min(Number(q.get("limit") ?? 50), 200);
      return json(list.slice(offset, offset + limit));
    };
    let m: string[] | null;

    if (path === "/health") return json({ status: "healthy" });
    // Test controls; they exist only in the mock.
    if (is("POST", "/__test/reset")) { reset(); return json({}); }
    if (is("POST", "/__test/expire")) { access.clear(); return json({}); }
    if (is("POST", "/__test/settings")) { Object.assign(db.tenants[String(body.tenant)].settings, body.settings); return json({}); }
    if (is("POST", "/__test/status")) {
      const t = db.tenants[String(body.tenant)];
      t.org.status = body.status as Tenant["org"]["status"]; t.exportReady = Boolean(body.exportReady); return json({});
    }
    if (is("POST", "/__test/delay")) { chatDelay = Number(body.ms); return json({}); }

    if (method !== "GET" && (!cookies.csrf_token || req.headers.get("x-csrf-token") !== cookies.csrf_token)) fail(403, "Cross-site check failed");

    // ---- sign-in ----
    if (is("POST", "/api/auth/login")) {
      if (body.password !== PASSWORD) fail(401, "Invalid credentials");
      return chooseTenant(String(body.email).toLowerCase(), body.tenant_id as string | undefined);
    }
    if (is("POST", "/api/auth/select-organisation")) return enterTenant(takeChallenge(body.challenge).email, String(body.tenant_id));
    if (is("GET", "/api/auth/google/start")) return new Response(null, { status: 302, headers: { Location: "http://localhost:3000/google-callback?code=mock&state=mock" } });
    if (is("GET", "/api/auth/google/callback")) return q.get("code") === "mock" ? chooseTenant("both@demo.test") : fail(401, "Google sign-in failed");
    if (is("POST", "/api/auth/mfa/verify")) {
      const c = takeChallenge(body.challenge);
      if (body.code !== MFA_CODE) fail(401, "Invalid code");
      const user = db.tenants[c.tenant!].users.find((u) => u.email === c.email)!;
      return signIn({ tenant: c.tenant!, user: user.id }, { status: "ok", role: user.role, tenant_id: c.tenant });
    }
    if (is("POST", "/api/auth/invite/accept") || is("POST", "/api/auth/reset")) {
      const token = String(body.token);
      if (!token.startsWith("valid") || usedTokens.has(token)) fail(400, "This link is invalid or has expired");
      if (String(body.password).length < 12) fail(400, "Password must have at least 12 characters");
      usedTokens.add(token);
      return json({ message: "Done" });
    }
    if (is("POST", "/api/auth/forgot")) return json({ message: "If the address is known, a link was sent" });
    if (is("POST", "/api/auth/refresh")) {
      const session = refresh.get(cookies.sentinel_refresh);
      return session ? signIn(session, { message: "ok" }) : fail(401, "Not signed in");
    }
    if (is("POST", "/api/platform/auth/login")) {
      if (body.email !== "platform@demo.test" || body.password !== PASSWORD) fail(401, "Invalid credentials");
      return json({ status: "mfa_required", challenge: challenge({ email: String(body.email), platform: true }) });
    }
    if (is("POST", "/api/platform/auth/mfa/verify")) {
      takeChallenge(body.challenge);
      return body.code === MFA_CODE ? signIn({ platform: true }, { status: "ok" }) : fail(401, "Invalid code");
    }

    const session = access.get(path.startsWith("/api/platform") ? cookies.sentinel_platform : cookies.sentinel_access);
    if (is("POST", "/api/auth/mfa/setup")) {
      const c = body.challenge ? takeChallenge(body.challenge) : null;
      if (!c && !session) fail(401, "Not signed in");
      if (!body.code) return json({ secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/SentinelOps:demo?secret=JBSWY3DPEHPK3PXP&issuer=SentinelOps" });
      if (body.code !== MFA_CODE) fail(400, "Invalid code");
      const codes = { recovery_codes: ["aaaa-1111", "bbbb-2222", "cccc-3333", "dddd-4444"] };
      if (!c) return json(codes);
      mfaReady.add(c.email);
      return signIn({ tenant: c.tenant!, user: db.tenants[c.tenant!].users.find((u) => u.email === c.email)!.id }, codes);
    }
    if (!session) return fail(401, "Not signed in");

    // ---- platform ----
    if ("platform" in session) {
      const orgs = Object.values(db.tenants);
      const org = (key: string) => db.tenants[key] ?? fail(404, "Not found");
      if (is("GET", "/api/platform/auth/me")) return json({ id: "platform-1", email: "platform@demo.test" });
      if (is("POST", "/api/platform/auth/logout")) { access.delete(cookies.sentinel_platform); return json({}, 204, ["sentinel_platform=; Path=/; Max-Age=0"]); }
      if (is("GET", "/api/platform/organisations")) return page(orgs.map((t) => t.org));
      if (is("POST", "/api/platform/organisations")) {
        if (orgs.some((t) => t.org.name === body.name)) fail(409, "An organisation with this name exists");
        const t = structuredClone(db.tenants.globex), key = id();
        t.org = { ...t.org, id: key, name: String(body.name), status: "setup", contract_terms: String(body.contract_terms) };
        t.users = [{ ...t.users[0], id: id(), email: String(body.admin_email), role: "admin", status: "invited", all_departments: true }];
        db.tenants[key] = t;
        return json(t.org, 201);
      }
      if ((m = is("PATCH", "/api/platform/organisations/:id"))) return json(Object.assign(org(m[0]).org, body));
      if ((m = is("POST", "/api/platform/organisations/:id/offboard"))) {
        const t = org(m[0]).org, b = body as unknown as OffboardRequest;
        if (b.confirm_name !== t.name) fail(400, "The typed name does not match");
        if (b.choice === "keep_until" && !(b.keep_until! > NOW.slice(0, 10))) fail(400, "Choose a future date");
        return json(Object.assign(t, { status: "offboarded", offboarding_choice: b.choice, keep_until: b.keep_until ?? null }));
      }
      if ((m = is("GET", "/api/platform/organisations/:id/users"))) return json({ users: org(m[0]).users, departments: org(m[0]).departments });
      if ((m = is("PUT", "/api/platform/organisations/:id/users/:user/grants"))) {
        const user = org(m[0]).users.find((u) => u.id === m![1]) ?? fail(404, "Not found");
        return json(Object.assign(user, body));
      }
      if ((m = is("GET", "/api/platform/organisations/:id/(documents|conversations)"))) {
        const t = org(m[0]);
        if (!t.requests.some((r) => r.status === "approved")) fail(403, "Access has not been approved");
        return m[1] === "documents" ? page(t.documents) : page(t.conversations.map((c) => ({ ...c, user_email: t.users.find((u) => u.id === c.user_id)!.email })));
      }
      if (is("PUT", "/api/platform/cap")) { db.capUsd = Number(body.monthly_usd); return json({ monthly_usd: db.capUsd }); }
      if (is("GET", "/api/platform/usage")) return json({ cap_usd: db.capUsd, used_usd: 3.2, organisations: orgs.map((t) => ({ id: t.org.id, name: t.org.name, used_usd: 1.6, limit_usd: t.settings.monthly_cap_usd })) });
      if (is("GET", "/api/platform/access-requests")) return page([...platformRequests, ...orgs.flatMap((t) => t.requests)].filter((r, i, all) => all.indexOf(r) === i));
      if (is("POST", "/api/platform/access-requests")) {
        const t = org(String(body.tenant_id));
        const request = { id: id(), tenant_id: t.org.id, tenant_name: t.org.name, requested_by: "platform@demo.test", reason: String(body.reason), status: "pending" as const, expires_at: null, created_at: NOW };
        t.requests.unshift(request); platformRequests.unshift(request);
        return json(request, 201);
      }
      return fail(404, "Not found");
    }

    // ---- organisation session ----
    const t = db.tenants[session.tenant];
    const user = t.users.find((u) => u.id === session.user && u.status === "active") ?? fail(401, "Not signed in");
    const level = t.settings.role_access_levels[user.role];
    const wide = user.role === "admin" && user.all_departments;
    const sees = (dept: string | null) => user.all_departments || (dept !== null && user.department_ids.includes(dept));
    const need = (role: Role) => { if (RANK[user.role] < RANK[role]) fail(403, "You do not have permission"); };
    const needWide = () => { if (!wide) fail(403, "You do not have permission"); };
    const me = (): Me => ({
      user_id: user.id, tenant_id: t.org.id, tenant_name: t.org.name, tenant_status: t.org.status, email: user.email,
      role: user.role, role_rank: RANK[user.role],
      allowed_tools: user.role === "viewer" ? ["search_policy_docs"] : ["query_cloud_spend", "report_security_incident", "search_policy_docs"],
      allowed_playbooks: ["hr_policy", "it_policy", "security_incident", ...(user.role === "viewer" ? [] : ["finops_ops"])],
      all_departments: user.all_departments, departments: t.departments.filter((d) => sees(d.id)), max_access_level: level,
      language: t.languages[user.id] ?? t.settings.default_language, languages: t.settings.languages,
      ai_ready: t.settings.ai_ready, chat_history: t.settings.chat_history, mfa_enabled: mfaReady.has(user.email),
    });
    if (is("GET", "/api/auth/me")) return json(me());
    if (is("PATCH", "/api/auth/me")) {
      if (!t.settings.languages.includes(body.language as Me["language"])) fail(400, "This language is not allowed");
      t.languages[user.id] = body.language as Me["language"];
      return json(me());
    }
    if (is("POST", "/api/auth/logout")) {
      access.delete(cookies.sentinel_access); refresh.delete(cookies.sentinel_refresh);
      return json({}, 204, ["sentinel_access=; Path=/; Max-Age=0", "sentinel_refresh=; Path=/; Max-Age=0"]);
    }
    if (is("GET", "/api/organisation/export")) {
      needWide();
      return t.exportReady ? new Response("export", { headers: { "Content-Type": "application/zip", "Content-Disposition": "attachment; filename=export.zip" } }) : fail(404, "The export is not ready");
    }
    if (t.org.status === "offboarded") fail(403, "This organisation has left");

    // ---- documents ----
    const readable = (d: DocumentItem) => (d.department_id === null || sees(d.department_id)) && d.access_level <= level;
    const findDocument = (key: string) => t.documents.find((d) => d.id === key && readable(d)) ?? fail(404, "Document not found");
    const mayManage = (dept: string | null) => { need("admin"); if (dept === null ? !wide : !sees(dept)) fail(403, "You do not have permission"); };
    const checkFile = (file: FormDataEntryValue | null | undefined) => {
      if (!file || typeof file === "string") return fail(400, "A file is required");
      if (file.size > 5 * 1024 * 1024) fail(413, "The file is larger than 5 MB");
      if (!/\.(pdf|txt|md|docx)$/i.test(file.name)) fail(400, "This file type is not allowed");
      return file;
    };
    if (is("GET", "/api/documents")) {
      const has = (key: string, value: string | null) => !q.get(key) || q.get(key) === value;
      return page(t.documents.filter((d) => readable(d) && has("category_id", d.category_id) && has("department_id", d.department_id)
        && (q.get("status") ? d.status === q.get("status") : d.status !== "archived") && d.title.toLowerCase().includes((q.get("q") ?? "").toLowerCase())));
    }
    if (is("POST", "/api/documents/upload")) {
      const dept = (form?.get("department_id") as string) || null;
      mayManage(dept);
      checkFile(form?.get("file"));
      if (!t.settings.ai_ready) fail(409, "Finish the organisation setup first");
      const category = t.categories.find((c) => c.id === form!.get("category_id")) ?? fail(400, "Unknown category");
      const doc: DocumentItem = {
        id: id(), document_group_id: id(), title: String(form!.get("title")), version: 1, category_id: category.id, category_name: category.name,
        department_id: dept, department_name: t.departments.find((d) => d.id === dept)?.name ?? null, access_level: Number(form!.get("access_level")),
        status: "queued", scan_status: t.settings.malware_scan ? "pending" : "not_scanned", error: null, file_sha256: "cd".repeat(32), created_at: NOW,
      };
      t.documents.unshift(doc);
      t.versions[doc.id] = [{ id: id(), version: 1, is_current: true, status: "queued", scan_status: doc.scan_status, file_sha256: doc.file_sha256, uploaded_by: user.email, created_at: NOW }];
      return json({ id: doc.id, status: "queued" }, 202);
    }
    if ((m = is("POST", "/api/documents/:id/versions"))) {
      const doc = findDocument(m[0]); mayManage(doc.department_id); checkFile(form?.get("file"));
      doc.version += 1; doc.status = "queued";
      t.versions[doc.id].forEach((v) => { v.is_current = false; });
      t.versions[doc.id].unshift({ id: id(), version: doc.version, is_current: true, status: "queued", scan_status: "not_scanned", file_sha256: "ef".repeat(32), uploaded_by: user.email, created_at: NOW });
      return json({ id: doc.id, status: "queued" }, 202);
    }
    if ((m = is("GET", "/api/documents/:id/versions"))) { needWide(); return json(t.versions[findDocument(m[0]).id]); }
    if ((m = is("GET", "/api/documents/:id/versions/:version/file"))) {
      needWide(); findDocument(m[0]);
      return new Response("old version", { headers: { "Content-Type": "application/octet-stream", "Content-Disposition": "attachment; filename=document.txt" } });
    }
    if ((m = is("DELETE", "/api/documents/:id(/permanent)?"))) {
      const doc = findDocument(m[0]);
      if (path.endsWith("/permanent")) needWide(); else mayManage(doc.department_id);
      if (q.get("confirm") !== "true") fail(400, "Confirmation is required");
      if (path.endsWith("/permanent")) t.documents.splice(t.documents.indexOf(doc), 1); else doc.status = "archived";
      return json({}, 204);
    }

    // ---- chat ----
    if (is("POST", "/api/chat/stream")) {
      const chat = body as unknown as ChatRequest, text = chat.message ?? "";
      if (!text || text.length > 4000) fail(400, "The message must have 1 to 4000 characters");
      if (!t.settings.languages.includes(chat.language)) fail(400, "This language is not allowed");
      if ((chat.history?.length ?? 0) > 6) fail(400, "Too many earlier turns");
      if (!t.settings.ai_ready) fail(409, "AI is not set up yet");
      if (/too fast/i.test(text)) fail(429, "Too many requests. Try again in a minute.");
      return stream(answer(chat, text));
    }
    function answer(chat: ChatRequest, text: string): StreamEvent[] {
      const events: StreamEvent[] = [];
      let conversation = t.conversations.find((c) => c.id === chat.conversation_id && c.user_id === user.id);
      events.push({ type: "progress", stage: "checking" });
      if (/ignore (all|previous)/i.test(text)) return [...events, { type: "blocked", message: "The request was blocked by the security checks." }];
      if (/spend limit/i.test(text)) return [...events, { type: "limit", message: "The daily limit for your department is reached." }];
      if (/break/i.test(text)) return [...events, { type: "error", message: "The AI provider did not answer." }];
      const incident = /phishing|incident/i.test(text), cost = /cost|spend/i.test(text);
      if (cost && user.role === "viewer") return [...events, { type: "blocked", message: "Your role cannot use cost analysis." }];
      events.push({ type: "progress", stage: "searching" }, { type: "tool_call", tool: cost ? "query_cloud_spend" : "search_policy_docs" });
      if (incident && t.settings.incident_roles.includes(user.role)) {
        const expires = new Date(Date.now() + 30 * 60_000).toISOString();
        const draft = { id: id(), summary: text, severity: "HIGH" as const, expires_at: expires };
        t.incidents.unshift({ ...draft, status: "draft", department_id: user.primary_department_id, department_name: null, reporter_email: user.email, email_status: null, created_at: NOW, confirmed_at: null });
        events.push({ type: "tool_call", tool: "report_security_incident" }, { type: "incident_draft", ...draft });
      }
      const turns = chat.history?.length ?? conversation?.messages.length ?? 0;
      const content = `[${chat.language}] Answer to: ${text} (earlier turns: ${turns})`;
      events.push({ type: "progress", stage: "writing" }, { type: "progress", stage: "reviewing" });
      if (t.settings.chat_history) {
        // Like the API: a conversation exists only once a question is answered.
        if (!conversation) {
          conversation = { id: id(), user_id: user.id, title: text.slice(0, 60), created_at: NOW, messages: [] };
          t.conversations.unshift(conversation);
        }
        conversation.messages.push({ role: "user", content: text, created_at: NOW }, { role: "assistant", content, created_at: NOW });
        events.push({ type: "conversation", conversation_id: conversation.id });
      }
      events.push({ type: "answer", content });
      if (t.settings.citations) events.push({ type: "citations", citations: [{ title: `${t.org.name} leave policy`, version: 2, chunk_id: "chunk-1" }] });
      events.push({ type: "proof", proof_hash: /no proof/i.test(text) ? "" : "feed".repeat(16), playbook: cost ? "finops_ops" : "hr_policy", tools: ["search_policy_docs"], model: "mock-low" });
      return events;
    }
    function stream(events: StreamEvent[]) {
      const encoder = new TextEncoder();
      return new Response(new ReadableStream({
        async start(controller) {
          for (const event of events) {
            if (chatDelay) await new Promise((done) => setTimeout(done, chatDelay));
            // Split each event in two parts, as a network can.
            const bytes = encoder.encode(`data: ${JSON.stringify(event)}\n\n`);
            controller.enqueue(bytes.slice(0, 9)); controller.enqueue(bytes.slice(9));
          }
          controller.close();
        },
      }), { headers: { "Content-Type": "text/event-stream" } });
    }
    const own = t.conversations.filter((c) => c.user_id === user.id);
    if (is("GET", "/api/chat/conversations")) return page(own.map(({ id: key, title, created_at }) => ({ id: key, title, created_at })));
    if ((m = is("GET", "/api/chat/conversations/:id"))) return json(own.find((c) => c.id === m![0]) ?? fail(404, "Not found"));
    if ((m = is("DELETE", "/api/chat/conversations/:id"))) {
      const found = own.find((c) => c.id === m![0]) ?? fail(404, "Not found");
      t.conversations.splice(t.conversations.indexOf(found), 1);
      return json({}, 204);
    }

    // ---- incidents and audit ----
    if ((m = is("POST", "/api/incidents/:id/(confirm|cancel)"))) {
      const incident = t.incidents.find((i) => i.id === m![0] && i.reporter_email === user.email) ?? fail(404, "Not found");
      if (incident.status !== "draft") fail(409, "This draft was already handled");
      if (incident.expires_at < new Date().toISOString()) fail(409, "This draft has expired");
      if (m[1] === "cancel") { t.incidents.splice(t.incidents.indexOf(incident), 1); return json({}, 204); }
      return json(Object.assign(incident, { status: "open", confirmed_at: NOW, email_status: "queued" }));
    }
    if (is("GET", "/api/incidents")) {
      need("analyst");
      return page(t.incidents.filter((i) => i.status !== "draft" && sees(i.department_id) && (!q.get("status") || i.status === q.get("status")) && (!q.get("severity") || i.severity === q.get("severity"))));
    }
    if ((m = is("PATCH", "/api/incidents/:id"))) {
      need("admin");
      return json(Object.assign(t.incidents.find((i) => i.id === m![0] && sees(i.department_id)) ?? fail(404, "Not found"), { status: body.status }));
    }
    if (is("GET", "/api/audit/logs")) {
      need("analyst");
      const between = (d: string) => (!q.get("date_from") || d.slice(0, 10) >= q.get("date_from")!) && (!q.get("date_to") || d.slice(0, 10) <= q.get("date_to")!);
      return page(t.logs.filter((l) => (l.department_ids.length ? l.department_ids.some(sees) : wide)
        && (!q.get("event") || l.event_type === q.get("event")) && (!q.get("severity") || l.severity === q.get("severity")) && between(l.created_at)));
    }

    // ---- organisation ----
    if (is("GET", "/api/organisation/categories")) return page(t.categories);
    if (path.startsWith("/api/organisation/")) {
      needWide();
      const target = (key: string): OrgUser => t.users.find((u) => u.id === key) ?? fail(404, "Not found");
      if (is("GET", "/api/organisation/users")) return page(t.users);
      if (is("POST", "/api/organisation/users")) {
        if (t.users.some((u) => u.email === body.email)) fail(409, "This person is already in the organisation");
        const added = { ...body, id: id(), status: "invited", created_at: NOW } as unknown as OrgUser;
        t.users.push(added);
        return json(added, 201);
      }
      if ((m = is("PATCH", "/api/organisation/users/:id"))) {
        if (m[0] === user.id) fail(403, "You cannot change your own access");
        return json(Object.assign(target(m[0]), body));
      }
      if ((m = is("POST", "/api/organisation/users/:id/reset"))) { target(m[0]); return json({ message: "Link sent" }); }
      if ((m = is("PUT", "/api/organisation/users/:id/grants"))) {
        if (m[0] === user.id) fail(403, "You cannot change your own access");
        return json(Object.assign(target(m[0]), body));
      }
      if ((m = is("(GET|POST|PATCH|DELETE)".includes(method) ? method : "", "/api/organisation/(departments|categories|approved-contacts)(?:/:id)?"))) {
        const list = { departments: t.departments, categories: t.categories, "approved-contacts": t.contacts }[m[0]] as ({ id: string; name?: string })[];
        if (method === "GET") return page(list);
        if (body.name && list.some((x) => x.name === body.name && x.id !== m![1])) fail(409, "This name is already used");
        if (method === "POST") { const item = { id: id(), created_at: NOW, ...body }; list.push(item); return json(item, 201); }
        const item = list.find((x) => x.id === m![1]) ?? fail(404, "Not found");
        if (method === "PATCH") return json(Object.assign(item, body));
        if (t.documents.some((d) => d.department_id === item.id || d.category_id === item.id)) fail(409, "This is still in use");
        list.splice(list.indexOf(item), 1);
        return json({}, 204);
      }
      if (is("GET", "/api/organisation/settings")) return json(t.settings);
      if (is("PATCH", "/api/organisation/settings")) {
        const { confirm_ai_mode, accept_gemini_warning, scan_existing_files: _scan, ...changes } = body;
        void _scan;
        const next = { ...t.settings, ...changes } as Tenant["settings"];
        const modeChanged = next.ai_mode !== t.settings.ai_mode || next.free_provider !== t.settings.free_provider;
        if (modeChanged && !confirm_ai_mode) fail(400, "Confirm the AI mode change");
        if (modeChanged && next.ai_mode === "free" && next.free_provider === "gemini" && !accept_gemini_warning) fail(400, "Accept the Gemini warning");
        if (next.ocr_provider === "openai" && next.redact_before_openai) fail(400, "OpenAI OCR cannot be used while redaction before OpenAI is on");
        next.missing_setup = [...(next.ai_mode ? [] : ["ai_mode" as const]), ...(next.timezone ? [] : ["timezone" as const]), ...(next.security_emails.length ? [] : ["security_emails" as const])];
        next.ai_ready = next.missing_setup.length === 0;
        t.settings = next;
        return json(next);
      }
      if (is("GET", "/api/organisation/spend")) {
        return json({
          month_used_usd: 4.1, month_limit_usd: t.settings.monthly_cap_usd, state: "low_cost", reason: "More than 80 percent of the monthly cap is used.",
          platform_cap_reached: false, reindex: { status: "paused", reason: "The monthly cap is reached." },
          daily: [
            { department_id: t.departments[0].id, department_name: "HR", user_email: null, used_usd: 0.2, limit_usd: t.settings.daily_limit_usd, state: "ok" },
            { department_id: t.departments[2].id, department_name: "Finance", user_email: null, used_usd: 1, limit_usd: t.settings.daily_limit_usd, state: "blocked" },
          ],
        });
      }
      if (is("GET", "/api/organisation/access-requests")) return page(t.requests);
      if ((m = is("POST", "/api/organisation/access-requests/:id"))) {
        const request = t.requests.find((r) => r.id === m![0]) ?? fail(404, "Not found");
        if (body.decision === "approve" && !body.expires_at) fail(400, "Choose how long access lasts");
        return json(Object.assign(request, { status: body.decision === "approve" ? "approved" : "denied", expires_at: body.expires_at ?? null }));
      }
    }
    return fail(404, "Not found");
  }

  const answerSafely = (req: Request) => route(req).catch((error: unknown) => {
    if (error instanceof HttpError) return json({ detail: error.message }, error.status);
    console.error(error);
    return json({ detail: "Internal error" }, 500);
  });
  return async function handle(req: Request): Promise<Response> {
    const res = await answerSafely(req);
    // Like the real API, the first response of any kind sets the cross-site cookie.
    if (!req.headers.get("cookie")?.includes("csrf_token=")) res.headers.append("Set-Cookie", `csrf_token=${id()}; Path=/; SameSite=Lax`);
    return res;
  };
}
