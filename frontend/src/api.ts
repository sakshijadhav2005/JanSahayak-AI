export type Lang = "en" | "hi" | "mr";

export interface Citation {
  marker?: string;
  source_id: string;
  title: string;
  publisher: string;
  url: string;
  pages: string;
  section?: string;
  version?: string;
  effective_from?: string | null;
  quote?: string;
}

export interface ChatResponse {
  answer: string;
  intent: string;
  generation_mode: string;
  verification_status: string;
  citations: Citation[];
  eligibility: { status: string; rules: RuleResult[] } | null;
  missing_information: string[];
  disclaimer: string;
}

export interface ConditionResult {
  field: string;
  operator: string;
  expected: unknown;
  supplied: unknown;
  status: "met" | "not_met" | "missing" | "invalid";
}

export interface RuleResult {
  rule_id: string;
  version: number;
  status: string;
  conditions: ConditionResult[];
  missing_fields: string[];
}

export interface EligibilityResponse {
  status: string;
  summary: string;
  rules: RuleResult[];
  sources: Citation[];
  disclaimer: string;
}

export interface SchemeSummary {
  text: string;
  language: Lang;
  source_id: string;
  source_title: string;
  pages: string;
  url: string;
}

export interface Scheme {
  id: string;
  name: string;
  department: string;
  jurisdiction: string;
  official_url: string;
  /** Present only when a reviewer approved it and its source is still approved. */
  summary: SchemeSummary | null;
  /** When reviewed information for the scheme last changed. */
  updated_at: string | null;
}

export type SectionKind = "about" | "eligibility" | "documents" | "application";

export interface SectionItem extends Citation {
  section: string;
  text: string;
  language: Lang;
}

export interface Checklist {
  kind: "documents" | "steps";
  language: Lang;
  items: { text: string; pages: number[] }[];
  source: { source_id: string; title: string; publisher: string; url: string; version: string; effective_from: string | null };
  reviewed_at: string | null;
}

export interface CompareItem extends Scheme {
  conditions: { field: string; operator: string; value: unknown; source_pages: number[] }[];
  documents: Checklist | null;
  steps: Checklist | null;
}

export interface FieldSpec {
  field: string;
  type: "text" | "number";
  options: string[] | null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new Error(typeof detail.detail === "string" ? detail.detail : `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  chat: (body: {
    message: string; language: Lang; jurisdiction: string; scheme_id?: string | null;
    history?: { role: "user" | "assistant"; text: string }[];
  }) =>
    request<ChatResponse>("/chat", { method: "POST", body: JSON.stringify(body) }),
  schemes: (jurisdiction: string, language: Lang) =>
    request<Scheme[]>(`/schemes?jurisdiction=${encodeURIComponent(jurisdiction)}&language=${language}`),
  scheme: (schemeId: string, language: Lang) =>
    request<Scheme>(`/schemes/${encodeURIComponent(schemeId)}?language=${language}`),
  section: (schemeId: string, kind: SectionKind) =>
    request<SectionItem[]>(`/schemes/${encodeURIComponent(schemeId)}/sections/${kind}`),
  compare: (ids: string[], language: Lang) =>
    request<CompareItem[]>(`/compare?ids=${ids.map(encodeURIComponent).join(",")}&language=${language}`),
  checklist: (schemeId: string, kind: "documents" | "steps", language: Lang) =>
    request<Checklist | null>(`/schemes/${encodeURIComponent(schemeId)}/checklist/${kind}?language=${language}`),
  fields: (schemeId: string) => request<FieldSpec[]>(`/schemes/${encodeURIComponent(schemeId)}/eligibility-fields`),
  evaluate: (body: { scheme_id: string; facts: Record<string, string | number | null>; language: Lang }) =>
    request<EligibilityResponse>("/eligibility/evaluate", { method: "POST", body: JSON.stringify(body) }),
  feedback: (body: { rating: "helpful" | "not_helpful" | "incorrect"; intent: string; citation_source_ids: string[] }) =>
    request<{ id: string }>("/feedback", { method: "POST", body: JSON.stringify(body) }),
};
