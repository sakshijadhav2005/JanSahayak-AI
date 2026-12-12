import type { Lang } from "../api";

/**
 * Staff session = an HTTP-only cookie set by the server (unreadable by page scripts)
 * plus a CSRF token kept in this module's memory and sent on every change request.
 * Nothing is written to localStorage or sessionStorage.
 */
let csrfToken: string | null = null;

export class AuthError extends Error {}
export class PasswordChangeRequired extends Error {}
/** The session still needs its second factor checked (or set up, for an admin). */
export class MfaRequired extends Error {}

export const LANG_NAMES: Record<Lang, string> = { en: "English", hi: "हिन्दी", mr: "मराठी" };

export type Role = "reviewer" | "admin";

export interface StaffUser {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  is_active: boolean;
  must_change_password: boolean;
  locked: boolean;
  last_login_at: string | null;
  mfa_enabled: boolean;
}

export interface MfaState {
  enabled: boolean;
  required: boolean;
  verified: boolean;
  recovery_codes_left: number;
}

/** The signed-in person, with the state of this session's second factor. */
export type Me = StaffUser & { mfa: MfaState };

interface MeResponse {
  user: StaffUser;
  csrf_token: string;
  mfa: MfaState;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? "GET";
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(method !== "GET" && csrfToken ? { "X-CSRF-Token": csrfToken } : {}),
      ...(init?.headers ?? {}),
    },
  });
  const body = await res.json().catch(() => ({}));
  const detail: string =
    typeof body.detail === "string" ? body.detail
      : Array.isArray(body.detail) ? body.detail.map((d: { msg: string }) => d.msg).join("; ")
        : `Request failed (${res.status})`;
  if (res.status === 401 && path !== "/auth/login") {
    csrfToken = null;
    throw new AuthError(path === "/auth/me" ? "" : "Your session ended. Sign in again.");
  }
  if (res.status === 403 && detail.startsWith("Set a new password")) throw new PasswordChangeRequired(detail);
  if (res.status === 403 && (detail === "Two-factor code required." || detail.startsWith("Set up two-factor"))) {
    throw new MfaRequired(detail);
  }
  if (!res.ok) throw new Error(detail);
  return body as T;
}

async function withSession(p: Promise<MeResponse>): Promise<Me> {
  const me = await p;
  csrfToken = me.csrf_token;
  return { ...me.user, mfa: me.mfa };
}

export type SummaryStatus = "draft" | "approved" | "rejected" | "superseded";

export interface AdminSummary {
  id: string;
  scheme_id: string;
  language: Lang;
  text: string;
  status: SummaryStatus;
  source_document_id: string;
  source_pages: number[];
  created_by: string;
  created_by_name: string;
  created_at: string;
  reviewed_by: string | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_notes: string;
}

export interface SummaryContext extends AdminSummary {
  scheme: { id: string; name: string } | null;
  source: {
    id: string; source_id: string; title: string; url: string; version: string; review_status: string; language: Lang;
  } | null;
  cited_text: { pages: [number, number]; section: string; text: string }[];
  current_approved: { id: string; text: string; reviewed_by: string | null; reviewed_by_name?: string } | null;
}

export type ChecklistKind = "documents" | "steps";

export interface AdminChecklist {
  id: string;
  scheme_id: string;
  kind: ChecklistKind;
  language: Lang;
  items: { text: string; pages: number[] }[];
  status: SummaryStatus;
  source_document_id: string;
  created_by: string;
  created_by_name: string;
  created_at: string;
  reviewed_by: string | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_notes: string;
}

export interface ChecklistContext extends AdminChecklist {
  scheme: { id: string; name: string } | null;
  source: SummaryContext["source"];
  cited_text: SummaryContext["cited_text"];
  current_approved: { id: string; items: { text: string; pages: number[] }[] } | null;
}

export const checklistApi = {
  list: (status?: SummaryStatus) => request<AdminChecklist[]>(`/admin/checklists${status ? `?status=${status}` : ""}`),
  get: (id: string) => request<ChecklistContext>(`/admin/checklists/${encodeURIComponent(id)}`),
  review: (id: string, decision: "approved" | "rejected", notes: string) =>
    request<AdminChecklist>(`/admin/checklists/${encodeURIComponent(id)}/review`, post({ decision, notes })),
  create: (schemeId: string, body: { kind: ChecklistKind; language: Lang; source_document_id: string; items: { text: string; pages: number[] }[] }) =>
    request<AdminChecklist>(`/admin/schemes/${encodeURIComponent(schemeId)}/checklists`, post(body)),
};

export type RuleOperator = "eq" | "ne" | "lt" | "lte" | "gt" | "gte" | "between" | "in" | "not_in";
export interface RuleCondition { field: string; operator: RuleOperator; value: unknown }

export interface AdminRule {
  id: string;
  rule_id: string;
  version: number;
  scheme_id: string;
  status: SummaryStatus;
  conditions: RuleCondition[];
  source_document_id: string;
  source_pages: number[];
  effective_from: string | null;
  effective_to: string | null;
  created_by: string | null;
  created_by_name: string | null;
  created_at: string;
  reviewed_by: string | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
}

export interface RuleContext extends AdminRule {
  scheme: { id: string; name: string } | null;
  source: SummaryContext["source"];
  cited_text: SummaryContext["cited_text"];
  current_approved: { id: string; version: number; conditions: RuleCondition[] } | null;
  other_rules: { rule_id: string; version: number; conditions: RuleCondition[] }[];
  review_notes: string;
}

export interface RuleDraft {
  rule_id: string;
  scheme_id: string;
  source_document_id: string;
  source_pages: number[];
  conditions: RuleCondition[];
  effective_from: string | null;
  effective_to: string | null;
}

export const rulesApi = {
  list: (status?: SummaryStatus) => request<AdminRule[]>(`/admin/rules${status ? `?status=${status}` : ""}`),
  get: (id: string) => request<RuleContext>(`/admin/rules/${encodeURIComponent(id)}`),
  review: (id: string, decision: "approved" | "rejected", notes: string) =>
    request<AdminRule>(`/admin/rules/${encodeURIComponent(id)}/review`, post({ decision, notes })),
  create: (body: RuleDraft) => request<AdminRule>("/admin/rules", post(body)),
};

export interface AdminSource {
  id: string;
  source_id: string;
  scheme_id: string | null;
  title: string;
  language: Lang;
  review_status: string;
  page_count: number;
  version_label: string;
  pages_needing_ocr?: number[];
  pages_ocr?: number[];
  chunks?: number;
}

export interface SourceCheck {
  status: "unchanged" | "changed" | "unreachable" | "refused";
  checked_at: string;
  http_status: number | null;
  detail: string;
  saved_as: string | null;
}

export interface Dashboard {
  waiting: { sources: number; summaries: number; checklists: number; rules: number };
  published: { schemes: number; sources: number; summaries: number; checklists: number };
  feedback_30_days: { helpful: number; not_helpful: number; incorrect: number };
  sources: (AdminSource & { last_check: SourceCheck | null })[];
  last_checked_at: string | null;
}

export const dashboardApi = {
  get: () => request<Dashboard>("/admin/dashboard"),
  runChecks: () => request<{ detail: string }>("/admin/source-checks/run", { method: "POST" }).then((r) => r.detail),
  chunks: (id: string) =>
    request<{ ordinal: number; pages: [number, number]; section: string; text: string }[]>(`/admin/sources/${encodeURIComponent(id)}/chunks`),
  reviewSource: (id: string, decision: "approved" | "rejected", notes: string) =>
    request<AdminSource>(`/admin/sources/${encodeURIComponent(id)}/review`, { method: "POST", body: JSON.stringify({ decision, notes }) }),
};

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const authApi = {
  me: () => withSession(request<MeResponse>("/auth/me")),
  login: (email: string, password: string) => withSession(request<MeResponse>("/auth/login", post({ email, password }))),
  logout: async () => {
    try {
      await request("/auth/logout", { method: "POST" });
    } finally {
      csrfToken = null;
    }
  },
  changePassword: (current_password: string, new_password: string) =>
    withSession(request<MeResponse>("/auth/password", post({ current_password, new_password }))),
};

/** Sign-in page options and password reset by email. None of these need a session. */
export const resetApi = {
  options: () => request<{
    password_reset_by_email: boolean; password_reset_minutes: number; password_login: boolean; sso: { label: string } | null;
  }>("/auth/options"),
  request: (email: string) => request<{ detail: string }>("/auth/password-reset/request", post({ email })).then((r) => r.detail),
  confirm: (token: string, new_password: string) =>
    request<{ ok: boolean }>("/auth/password-reset/confirm", post({ token, new_password })),
};

export const mfaApi = {
  setup: () => request<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup", { method: "POST" }),
  enable: async (code: string) => {
    const r = await request<MeResponse & { recovery_codes: string[] }>("/auth/mfa/enable", post({ code }));
    return { me: await withSession(Promise.resolve(r)), recoveryCodes: r.recovery_codes };
  },
  verify: (code: string) => withSession(request<MeResponse>("/auth/mfa/verify", post({ code }))),
  newRecoveryCodes: (code: string) =>
    request<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes", post({ code })).then((r) => r.recovery_codes),
};

export const usersApi = {
  list: () => request<StaffUser[]>("/admin/users"),
  create: (body: { email: string; display_name: string; role: Role; temporary_password: string }) =>
    request<StaffUser>("/admin/users", post(body)),
  update: (id: string, body: { role?: Role; is_active?: boolean }) =>
    request<StaffUser>(`/admin/users/${encodeURIComponent(id)}`, post(body)),
  resetPassword: (id: string, temporary_password: string) =>
    request<StaffUser>(`/admin/users/${encodeURIComponent(id)}/reset-password`, post({ temporary_password })),
  sendResetLink: (id: string) =>
    request<{ detail: string }>(`/admin/users/${encodeURIComponent(id)}/send-reset-link`, { method: "POST" }).then((r) => r.detail),
  resetTwoFactor: (id: string) => request<StaffUser>(`/admin/users/${encodeURIComponent(id)}/reset-2fa`, { method: "POST" }),
};

export const adminApi = {
  summaries: (status?: SummaryStatus) => request<AdminSummary[]>(`/admin/summaries${status ? `?status=${status}` : ""}`),
  summary: (id: string) => request<SummaryContext>(`/admin/summaries/${encodeURIComponent(id)}`),
  review: (id: string, decision: "approved" | "rejected", notes: string) =>
    request<AdminSummary>(`/admin/summaries/${encodeURIComponent(id)}/review`, post({ decision, notes })),
  create: (schemeId: string, body: { language: Lang; text: string; source_document_id: string; source_pages: number[] }) =>
    request<AdminSummary>(`/admin/schemes/${encodeURIComponent(schemeId)}/summaries`, post(body)),
  sources: () => request<AdminSource[]>("/admin/sources"),
};

/** A random temporary password for an admin to hand over; the person must change it on first sign-in. */
export function generateTemporaryPassword(): string {
  const alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  const chars = Array.from(bytes, (b) => alphabet[b % alphabet.length]).join("");
  return `${chars.slice(0, 4)}-${chars.slice(4, 8)}-${chars.slice(8, 12)}-${chars.slice(12, 16)}`;
}
