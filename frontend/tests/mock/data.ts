import type {
  AccessRequest, ApprovedContact, AuditLog, Category, ConversationDetail, DocumentItem, DocumentVersion, IdName,
  Incident, Organisation, OrgSettings, OrgUser,
} from "../../src/types/api.ts";

export const PASSWORD = "demo-password-123";
export const MFA_CODE = "123456";
export const NOW = "2026-12-01T09:00:00Z";

export interface Tenant {
  org: Organisation;
  settings: OrgSettings;
  departments: IdName[];
  categories: Category[];
  contacts: ApprovedContact[];
  users: OrgUser[];
  documents: DocumentItem[];
  versions: Record<string, DocumentVersion[]>;
  incidents: (Incident & { expires_at: string })[];
  logs: (AuditLog & { department_ids: string[] })[];
  conversations: (ConversationDetail & { user_id: string })[];
  requests: AccessRequest[];
  languages: Record<string, OrgSettings["default_language"]>;
  exportReady: boolean;
}

const settings = (): OrgSettings => ({
  ai_mode: "paid", free_provider: "gemini", ocr_provider: "tesseract", safety_check: false, malware_scan: false,
  chat_history: false, google_login: false, citations: true, mfa_policy: "admins",
  redaction: ["email", "national_id", "phone", "bank"], redact_before_openai: true,
  log_retention_days: 365, chat_retention_days: 365, role_access_levels: { viewer: 1, analyst: 2, admin: 3 },
  chat_rate_per_minute: 10, lockout_attempts: 5, lockout_minutes: 15, spend_mode: "department", daily_limit_usd: 1,
  monthly_cap_usd: 5, incident_roles: ["analyst", "admin"], security_emails: ["security@demo.test"],
  timezone: "Asia/Kolkata", languages: ["en", "hi", "ta"], default_language: "en",
  ai_ready: true, missing_setup: [], lm_studio_available: true,
});

function tenant(key: string, name: string): Tenant {
  const departments = ["HR", "IT", "Finance"].map((n) => ({ id: `${key}-dept-${n.toLowerCase()}`, name: n }));
  const [hr, it, finance] = departments;
  const user = (email: string, role: OrgUser["role"], ids: string[], all = false): OrgUser => ({
    id: `${key}-user-${email.split("@")[0]}`, email, role, status: "active", all_departments: all,
    department_ids: ids, primary_department_id: ids[0] ?? hr.id, created_at: NOW,
  });
  const categories: Category[] = [
    { id: `${key}-cat-hr`, name: "HR", playbook: "hr_policy" },
    { id: `${key}-cat-it`, name: "IT", playbook: "it_policy" },
  ];
  const document = (n: number, title: string, dept: IdName | null, level: number, extra: Partial<DocumentItem> = {}): DocumentItem => ({
    id: `${key}-doc-${n}`, document_group_id: `${key}-group-${n}`, title, version: 1, category_id: categories[0].id,
    category_name: "HR", department_id: dept?.id ?? null, department_name: dept?.name ?? null, access_level: level,
    status: "ready", scan_status: "not_scanned", error: null, file_sha256: "ab".repeat(32), created_at: NOW, ...extra,
  });
  const documents = [
    document(1, `${name} leave policy`, null, 1, { version: 2 }),
    document(2, `${name} laptop policy`, it, 1),
    document(3, `${name} finance controls`, finance, 2),
    document(4, `${name} salary bands`, hr, 3),
    document(5, `${name} held file`, hr, 1, { status: "held", scan_status: "failed" }),
    document(6, `${name} broken scan`, hr, 1, { status: "failed", error: "No readable text was found" }),
  ];
  const version = (d: DocumentItem, v: number): DocumentVersion => ({
    id: `${d.id}-v${v}`, version: v, is_current: v === d.version, status: d.status, scan_status: d.scan_status,
    file_sha256: d.file_sha256, uploaded_by: "admin@demo.test", created_at: NOW,
  });
  const log = (n: number, event: string, severity: string, dept: IdName | null, proof: string | null): Tenant["logs"][number] => ({
    id: `${key}-log-${n}`, event_type: event, severity, user_email: "viewer@demo.test", departments: dept ? [dept.name] : [],
    department_ids: dept ? [dept.id] : [], playbook_used: proof ? "hr_policy" : null, model_routed: proof ? "mock-low" : null,
    tools_invoked: proof ? ["search_policy_docs"] : null, proof_hash: proof, details: null, created_at: NOW,
  });
  return {
    org: { id: key, name, status: "active", contract_terms: "Delete within 30 days of leaving.", offboarding_choice: null, keep_until: null, created_at: NOW },
    settings: settings(), departments, categories, contacts: [],
    users: [
      user("viewer@demo.test", "viewer", [hr.id]),
      user("analyst@demo.test", "analyst", [finance.id, it.id]),
      user("deptadmin@demo.test", "admin", [it.id]),
      user("admin@demo.test", "admin", [], true),
    ],
    documents,
    versions: Object.fromEntries(documents.map((d) => [d.id, Array.from({ length: d.version }, (_, i) => version(d, d.version - i))])),
    incidents: [{
      id: `${key}-inc-1`, summary: "Phishing email reported by two people", severity: "MEDIUM", status: "open",
      department_id: it.id, department_name: "IT", reporter_email: "analyst@demo.test", email_status: "failed",
      created_at: NOW, confirmed_at: NOW, expires_at: NOW,
    }],
    logs: [
      log(1, "REQUEST_COMPLETED", "LOW", finance, "c0ffee".repeat(10) + "beef"),
      log(2, "PROMPT_INJECTION_BLOCKED", "HIGH", it, null),
      log(3, "SETTING_CHANGED", "LOW", null, null),
    ],
    conversations: [], languages: {}, exportReady: false,
    requests: [{
      id: `${key}-req-1`, tenant_id: key, tenant_name: name, requested_by: "platform@demo.test",
      reason: "Investigate a failed upload", status: "pending", expires_at: null, created_at: NOW,
    }],
  };
}

export function seed(): { tenants: Record<string, Tenant>; capUsd: number } {
  const acme = tenant("acme", "Acme");
  const globex = tenant("globex", "Globex");
  const both = (t: Tenant, role: OrgUser["role"], ids: string[]) =>
    t.users.push({ ...t.users[0], id: `${t.org.id}-user-both`, email: "both@demo.test", role, department_ids: ids, primary_department_id: ids[0] });
  both(acme, "viewer", [acme.departments[0].id]);
  both(globex, "analyst", [globex.departments[2].id]);
  // Only Acme owns the single-organisation people; Globex keeps the shared person and its own Admin.
  globex.users = globex.users.filter((u) => u.email === "both@demo.test");
  globex.users.push({ ...acme.users[3], id: "globex-user-newadmin", email: "newadmin@demo.test" });
  globex.settings = { ...globex.settings, ai_mode: null, timezone: null, security_emails: [], ai_ready: false, missing_setup: ["ai_mode", "timezone", "security_emails"], mfa_policy: "off" };
  return { tenants: { acme, globex }, capUsd: 25 };
}
