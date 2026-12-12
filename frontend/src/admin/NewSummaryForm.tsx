import { useEffect, useMemo, useState, type FormEvent } from "react";
import type { Lang, Scheme } from "../api";
import { adminApi, AuthError, LANG_NAMES, type AdminSource, type AdminSummary } from "./adminApi";

const MAX = 240;

export function parsePages(raw: string): number[] | null {
  const parts = raw.split(/[,\s]+/).filter(Boolean);
  if (!parts.length) return null;
  const pages: number[] = [];
  for (const p of parts) {
    const range = p.match(/^(\d+)-(\d+)$/);
    if (range) {
      const [a, b] = [Number(range[1]), Number(range[2])];
      if (a > b || b - a > 50) return null;
      for (let i = a; i <= b; i++) pages.push(i);
    } else if (/^\d+$/.test(p)) pages.push(Number(p));
    else return null;
  }
  return [...new Set(pages)];
}

export function NewSummaryForm({
  schemes, onCreated, onCancel, onError,
}: { schemes: Scheme[]; onCreated: (s: AdminSummary) => void; onCancel: () => void; onError: (e: unknown) => void }) {
  const [sources, setSources] = useState<AdminSource[]>([]);
  const [schemeId, setSchemeId] = useState("");
  const [language, setLanguage] = useState<Lang>("en");
  const [sourceId, setSourceId] = useState("");
  const [pagesRaw, setPagesRaw] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    adminApi.sources().then(setSources).catch(onError);
  }, [onError]);

  const schemeSources = useMemo(
    () => sources.filter((s) => s.scheme_id === schemeId && (s.review_status === "approved" || s.review_status === "pending")),
    [sources, schemeId],
  );
  const source = schemeSources.find((s) => s.id === sourceId);
  const pages = parsePages(pagesRaw);
  const pagesValid = !!pages && !!source && pages.every((p) => p >= 1 && p <= source.page_count);

  useEffect(() => {
    setSourceId(schemeSources.length === 1 ? schemeSources[0].id : "");
  }, [schemeSources]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!pages || !pagesValid) return;
    setBusy(true);
    setError("");
    try {
      onCreated(await adminApi.create(schemeId, { language, text: text.trim(), source_document_id: sourceId, source_pages: pages }));
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setError(err instanceof Error ? err.message : "Couldn't save the draft.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="new-summary" onSubmit={submit}>
      <h2>Write a summary</h2>
      <p className="muted">
        One or two plain sentences on what the scheme gives and who it's for, taken from the official document. Another reviewer approves it before it's shown.
      </p>

      <div className="new-row">
        <label>
          <span>Scheme</span>
          <select value={schemeId} onChange={(e) => setSchemeId(e.target.value)} required>
            <option value="">Choose a scheme</option>
            {schemes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>
          <span>Language</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
            {(Object.keys(LANG_NAMES) as Lang[]).map((l) => <option key={l} value={l}>{LANG_NAMES[l]}</option>)}
          </select>
        </label>
      </div>

      <div className="new-row">
        <label>
          <span>Source document</span>
          <select value={sourceId} onChange={(e) => setSourceId(e.target.value)} required disabled={!schemeId}>
            <option value="">{schemeId && !schemeSources.length ? "No sources for this scheme yet" : "Choose a source"}</option>
            {schemeSources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title} ({s.version_label || "no version"}, {s.review_status})
              </option>
            ))}
          </select>
        </label>
        <label className="narrow">
          <span>Pages</span>
          <input
            value={pagesRaw}
            onChange={(e) => setPagesRaw(e.target.value)}
            placeholder="e.g. 2 or 3-4"
            aria-invalid={pagesRaw !== "" && !pagesValid}
            required
          />
          {source && pagesRaw && !pagesValid && <small className="error">Use pages 1–{source.page_count}.</small>}
        </label>
      </div>
      {source?.review_status === "pending" && (
        <p className="review-warn">This source is still pending. You can save a draft, but it can't be approved until the source is.</p>
      )}

      <label>
        <span>Summary</span>
        <textarea rows={3} maxLength={MAX} value={text} lang={language} onChange={(e) => setText(e.target.value)} required />
        <small className={text.length > MAX - 20 ? "counter near" : "counter"}>{text.length} of {MAX} characters</small>
      </label>
      <p className="muted small">
        Any number you write (amounts, ages, years) must appear on the cited pages, or the draft is refused.
      </p>

      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || !schemeId || !sourceId || !pagesValid || text.trim().length < 10}>
          Save draft for review
        </button>
        <button type="button" className="chip" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
