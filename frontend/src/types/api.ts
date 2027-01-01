// Request and response shapes for every endpoint in design section 24, plus the approved additions.
// Conventions: snake_case JSON; lists are plain arrays paged with limit and offset; errors are {"detail": text};
// times are ISO 8601 UTC strings; money is a JSON number in USD; change requests send X-CSRF-Token.

export type Role = "viewer" | "analyst" | "admin";
export type Language = "en" | "hi" | "ta";
export type Severity = "LOW" | "MEDIUM" | "HIGH";
export type Playbook = "hr_policy" | "it_policy" | "finops_ops" | "security_incident" | "general_policy";
export interface ApiErrorBody { detail: string }
export interface Page { limit?: number; offset?: number }
export interface IdName { id: string; name: string }

// ---- /api/auth ----
// POST /login {email, password, tenant_id?}; POST /select-organisation {challenge, tenant_id};
// GET /google/callback?code&state; POST /mfa/verify {challenge, code}. All return LoginResult, never a token.
// Google redirects the browser to the frontend page /google-callback, which passes code and state to the API.
export interface LoginRequest { email: string; password: string; tenant_id?: string }
export type LoginResult =
  | { status: "ok"; role: Role; tenant_id: string }
  | { status: "choose_organisation"; challenge: string; organisations: { tenant_id: string; name: string }[] }
  | { status: "mfa_required"; challenge: string }
  | { status: "mfa_setup_required"; challenge: string };
// POST /mfa/setup {challenge?} starts; {challenge?, code} finishes, sets cookies and returns the codes once.
// challenge is omitted when already signed in.
export interface MfaSetupStart { secret: string; otpauth_uri: string }
export interface MfaSetupDone { recovery_codes: string[] }
// POST /invite/accept {token, password}: a new person sets it, an existing account must match it.
// POST /forgot {email}; POST /reset {token, password}; POST /refresh; POST /logout
export interface Message { message: string }
// GET /me; PATCH /me {language} returns Me
export interface Me {
  user_id: string; tenant_id: string; tenant_name: string;
  tenant_status: "setup" | "active" | "suspended" | "offboarded";
  email: string; role: Role; role_rank: number;
  allowed_tools: string[]; allowed_playbooks: string[];
  all_departments: boolean;
  departments: IdName[]; // the granted ones; every department when all_departments is true
  max_access_level: number;
  language: Language; languages: Language[];
  ai_ready: boolean; chat_history: boolean; mfa_enabled: boolean;
}

// ---- /api/documents ----
export type DocumentStatus = "queued" | "held" | "processing" | "ready" | "failed" | "archived";
export type ScanStatus = "pending" | "clean" | "infected" | "failed" | "not_scanned";
// GET ?limit&offset&category_id&department_id&status&q
export interface DocumentFilters extends Page { category_id?: string; department_id?: string; status?: string; q?: string }
export interface DocumentItem {
  id: string; document_group_id: string; title: string; version: number;
  category_id: string; category_name: string;
  department_id: string | null; department_name: string | null; // null means organisation-wide
  access_level: number; status: DocumentStatus; scan_status: ScanStatus;
  error: string | null; file_sha256: string; created_at: string;
}
// POST /upload multipart: title, category_id, access_level, department_id (omitted when organisation-wide), file
// POST /{id}/versions multipart: file. Both 202.
export interface UploadAccepted { id: string; status: DocumentStatus }
// GET /{id}/versions; GET /{id}/versions/{version}/file
export interface DocumentVersion {
  id: string; version: number; is_current: boolean; status: DocumentStatus; scan_status: ScanStatus;
  file_sha256: string; uploaded_by: string | null; created_at: string;
}
// DELETE /{id}?confirm=true archives; DELETE /{id}/permanent?confirm=true. Both 204.

// ---- /api/chat ----
export interface ChatTurn { role: "user" | "assistant"; content: string }
export interface ChatRequest { message: string; language: Language; conversation_id?: string; history?: ChatTurn[] }
export type Stage = "checking" | "searching" | "writing" | "reviewing";
export interface Citation { title: string; version: number; chunk_id: string }
export interface IncidentDraft { id: string; summary: string; severity: Severity; expires_at: string }
export interface Proof { proof_hash: string; playbook: string; tools: string[]; model: string }
export type StreamEvent =
  | { type: "conversation"; conversation_id: string } // just before the answer, only when history is on
  | { type: "progress"; stage: Stage }
  | { type: "tool_call"; tool: string }
  | ({ type: "incident_draft" } & IncidentDraft)
  | { type: "answer"; content: string }
  | { type: "citations"; citations: Citation[] }
  | ({ type: "proof" } & Proof)
  | { type: "blocked" | "limit" | "error"; message: string };
// GET /conversations; GET, DELETE /conversations/{id}
export interface Conversation { id: string; title: string; created_at: string }
export interface ConversationDetail extends Conversation { messages: (ChatTurn & { created_at: string })[] }

// ---- /api/incidents ----
export type IncidentStatus = "draft" | "open" | "acknowledged" | "closed";
// GET ?limit&offset&status&severity; PATCH /{id} {status}; POST /{id}/confirm returns Incident; POST /{id}/cancel 204
export interface Incident {
  id: string; summary: string; severity: Severity; status: IncidentStatus;
  department_id: string | null; department_name: string | null; reporter_email: string | null;
  email_status: "queued" | "sent" | "failed" | null; created_at: string; confirmed_at: string | null;
}

// ---- /api/audit/logs ----
// GET ?limit&offset&event&severity&date_from&date_to (dates are YYYY-MM-DD)
export interface AuditFilters extends Page { event?: string; severity?: string; date_from?: string; date_to?: string }
export interface AuditLog {
  id: string; event_type: string; severity: string; user_email: string | null; departments: string[];
  playbook_used: string | null; model_routed: string | null; tools_invoked: string[] | null;
  proof_hash: string | null; details: Record<string, unknown> | null; created_at: string;
}

// ---- /api/organisation ----
export interface Grants { all_departments: boolean; department_ids: string[]; primary_department_id: string | null }
// GET /users; POST /users (invite) InviteRequest 201; PATCH /users/{id} {role?, status?: "active"|"disabled"};
// POST /users/{id}/reset sends a link; PUT /users/{id}/grants Grants. Each but reset returns OrgUser.
export interface OrgUser extends Grants { id: string; email: string; role: Role; status: "invited" | "active" | "disabled"; created_at: string }
export interface InviteRequest extends Grants { email: string; role: Role }
// GET, POST /departments {name}; PATCH, DELETE /departments/{id}. Response IdName.
// GET, POST /categories {name, playbook}; PATCH, DELETE /categories/{id}. GET is open to every signed-in user.
export interface Category extends IdName { playbook: Playbook }
// GET, POST /approved-contacts; DELETE /approved-contacts/{id}
export interface ApprovedContactInput { type: "email" | "phone"; value: string; label: string }
export interface ApprovedContact extends ApprovedContactInput { id: string; created_at: string }
// GET, PATCH /settings
export type RedactionType = "email" | "national_id" | "phone" | "bank";
export interface EditableSettings {
  ai_mode: "free" | "paid" | null; free_provider: "gemini" | "lm_studio";
  ocr_provider: "tesseract" | "azure" | "openai";
  safety_check: boolean; malware_scan: boolean; chat_history: boolean; google_login: boolean; citations: boolean;
  mfa_policy: "off" | "admins" | "everyone";
  redaction: RedactionType[]; redact_before_openai: boolean;
  log_retention_days: number; chat_retention_days: number;
  role_access_levels: Record<Role, number>;
  chat_rate_per_minute: number; lockout_attempts: number; lockout_minutes: number;
  spend_mode: "department" | "department_user"; daily_limit_usd: number; monthly_cap_usd: number;
  incident_roles: Role[]; security_emails: string[]; timezone: string | null;
  languages: Language[]; default_language: Language;
}
export interface OrgSettings extends EditableSettings {
  ai_ready: boolean; missing_setup: ("ai_mode" | "timezone" | "security_emails")[];
  lm_studio_available: boolean; // true only when APP_ENV is development
}
// confirm_ai_mode is required when ai_mode or free_provider changes, accept_gemini_warning when it becomes free with gemini
export type SettingsPatch = Partial<EditableSettings> & {
  confirm_ai_mode?: boolean; accept_gemini_warning?: boolean; scan_existing_files?: boolean;
};
// GET /spend
export type SpendState = "ok" | "low_cost" | "blocked";
export interface DailySpend { department_id: string | null; department_name: string | null; // null: people without a primary department
  user_email: string | null; used_usd: number; limit_usd: number; state: SpendState }
export interface OrgSpend {
  month_used_usd: number; month_limit_usd: number; state: SpendState; reason: string | null;
  platform_cap_reached: boolean; daily: DailySpend[];
  reindex: { status: "running" | "paused"; reason: string | null } | null;
}
// GET /access-requests; POST /access-requests/{id} {decision, expires_at when approving}
export type AccessRequestStatus = "pending" | "approved" | "denied" | "expired";
export interface AccessRequest {
  id: string; tenant_id: string; tenant_name: string; requested_by: string; reason: string;
  status: AccessRequestStatus; expires_at: string | null; created_at: string;
}
export interface AccessDecision { decision: "approve" | "deny"; expires_at?: string }
// GET /export: the file, or 404 until it is ready

// ---- /api/platform ----
// /auth/login {email, password}, /auth/mfa/setup and /auth/mfa/verify work like /api/auth; status "ok" has no role or tenant
export type PlatformLoginResult = { status: "ok" } | { status: "mfa_required" | "mfa_setup_required"; challenge: string };
export interface PlatformMe { id: string; email: string }
export type OffboardChoice = "export_then_delete" | "delete_now" | "keep_until";
// GET /organisations; POST OrganisationCreate 201; PATCH /organisations/{id} {name?, status?: "active"|"suspended", contract_terms?}
export interface Organisation {
  id: string; name: string; status: Me["tenant_status"]; contract_terms: string;
  offboarding_choice: OffboardChoice | null; keep_until: string | null; created_at: string;
}
export interface OrganisationCreate { name: string; admin_email: string; contract_terms: string }
// POST /organisations/{id}/offboard; confirm_name must equal the organisation name; keep_until is YYYY-MM-DD
export interface OffboardRequest { choice: OffboardChoice; keep_until?: string; reason: string; confirm_name: string }
// GET /organisations/{id}/users, needed to grant; PUT /organisations/{id}/users/{user_id}/grants Grants
export interface OrganisationUsers { users: OrgUser[]; departments: IdName[] }
// PUT /cap {monthly_usd}; GET /usage
export interface PlatformUsage {
  cap_usd: number; used_usd: number;
  organisations: { id: string; name: string; used_usd: number; limit_usd: number }[];
}
// GET, POST /access-requests {tenant_id, reason}
// GET /organisations/{id}/documents returns DocumentItem[]; /conversations returns PlatformConversation[]; 403 unless approved
export interface PlatformConversation extends ConversationDetail { user_email: string }
