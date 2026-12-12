import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { api, type Lang, type Scheme } from "../api";
import {
  adminApi, AuthError, checklistApi, LANG_NAMES,
  type AdminChecklist, type AdminSource, type ChecklistContext, type ChecklistKind, type StaffUser, type SummaryStatus,
} from "./adminApi";
import { parsePages } from "./NewSummaryForm";
import { HighlightNumbers } from "./SummaryReview";

const FILTERS: { status: SummaryStatus; label: string }[] = [
  { status: "draft", label: "Waiting for review" },
  { status: "approved", label: "Published" },
  { status: "rejected", label: "Rejected" },
  { status: "superseded", label: "Replaced" },
];
const KIND_NAMES: Record<ChecklistKind, string> = { documents: "Documents to bring", steps: "Steps to apply" };
const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");

/** "Income certificate | 3" or "Apply online | 3-4": one item per line, pages after a bar. */
function parseItems(raw: string): { items: { text: string; pages: number[] }[]; problem: string } {
  const items: { text: string; pages: number[] }[] = [];
  const lines = raw.split("\n").map((l) => l.trim()).filter(Boolean);
  for (const [i, line] of lines.entries()) {
    const bar = line.lastIndexOf("|");
    const text = (bar >= 0 ? line.slice(0, bar) : line).trim();
    const pages = bar >= 0 ? parsePages(line.slice(bar + 1)) : null;
    if (!text) return { items, problem: `Line ${i + 1} has no text.` };
    if (!pages) return { items, problem: `Line ${i + 1} needs its page after a bar, like "Income certificate | 3".` };
    items.push({ text, pages });
  }
  return { items, problem: lines.length ? "" : "Add at least one item." };
}

function NewChecklistForm({
  schemes, onCreated, onCancel, onError,
}: { schemes: Scheme[]; onCreated: (c: AdminChecklist) => void; onCancel: () => void; onError: (e: unknown) => void }) {
  const [sources, setSources] = useState<AdminSource[]>([]);
  const [schemeId, setSchemeId] = useState("");
  const [kind, setKind] = useState<ChecklistKind>("documents");
  const [language, setLanguage] = useState<Lang>("en");
  const [sourceId, setSourceId] = useState("");
  const [raw, setRaw] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    adminApi.sources().then(setSources).catch(onError);
  }, [onError]);
  const schemeSources = useMemo(
    () => sources.filter((s) => s.scheme_id === schemeId && (s.review_status === "approved" || s.review_status === "pending")),
    [sources, schemeId],
  );
  useEffect(() => {
    setSourceId(schemeSources.length === 1 ? schemeSources[0].id : "");
  }, [schemeSources]);
  const { items, problem } = parseItems(raw);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (problem) return;
    setBusy(true);
    setError("");
    try {
      onCreated(await checklistApi.create(schemeId, { kind, language, source_document_id: sourceId, items }));
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setError(err instanceof Error ? err.message : "Couldn't save the draft.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="new-summary" onSubmit={submit}>
      <h2>Write a checklist</h2>
      <p className="muted">
        The documents a person should bring, or the steps to apply, in order, as the official document gives them.
        Another reviewer approves it before it's shown.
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
          <span>List</span>
          <select value={kind} onChange={(e) => setKind(e.target.value as ChecklistKind)}>
            <option value="documents">{KIND_NAMES.documents}</option>
            <option value="steps">{KIND_NAMES.steps}</option>
          </select>
        </label>
        <label>
          <span>Language</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
            {(Object.keys(LANG_NAMES) as Lang[]).map((l) => <option key={l} value={l}>{LANG_NAMES[l]}</option>)}
          </select>
        </label>
      </div>
      <label>
        <span>Source document</span>
        <select value={sourceId} onChange={(e) => setSourceId(e.target.value)} required disabled={!schemeId}>
          <option value="">{schemeId && !schemeSources.length ? "No source registered for this scheme" : "Choose a source"}</option>
          {schemeSources.map((s) => (
            <option key={s.id} value={s.id}>{s.title} ({s.review_status}, {s.page_count} pages)</option>
          ))}
        </select>
      </label>
      <label>
        <span>Items, one per line, with the page after a bar</span>
        <textarea
          rows={7}
          value={raw}
          onChange={(e) => setRaw(e.target.value)}
          lang={language}
          placeholder={kind === "documents" ? "Income certificate | 3\nDomicile certificate | 3" : "Register on the official portal | 4\nUpload the documents | 4"}
          required
        />
        {raw.trim() && problem && <small className="error">{problem}</small>}
        {!problem && <small className="muted">{items.length} item{items.length === 1 ? "" : "s"}. Numbers must appear on the page each item cites.</small>}
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || !!problem || !sourceId}>Save draft for review</button>
        <button type="button" className="chip" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function ItemList({ kind, items, lang }: { kind: ChecklistKind; items: { text: string; pages: number[] }[]; lang: Lang }) {
  const List = kind === "steps" ? "ol" : "ul";
  return (
    <List className="review-items" lang={lang}>
      {items.map((it, i) => (
        <li key={i}><HighlightNumbers text={it.text} /> <span className="muted small">(page {it.pages.join(", ")})</span></li>
      ))}
    </List>
  );
}

function ChecklistReview({
  id, me, onError, onDecided,
}: { id: string; me: StaffUser; onError: (e: unknown) => void; onDecided: (d: "approved" | "rejected") => void }) {
  const [ctx, setCtx] = useState<ChecklistContext | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    checklistApi.get(id).then(setCtx).catch(onError);
  }, [id, onError]);
  if (!ctx) return <p className="muted">Loading…</p>;

  const isDraft = ctx.status === "draft";
  const ownDraft = ctx.created_by === me.id;
  const sourceApproved = ctx.source?.review_status === "approved";

  async function decide(decision: "approved" | "rejected") {
    setBusy(true);
    try {
      await checklistApi.review(id, decision, notes.trim());
      onDecided(decision);
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="review">
      <header className="review-head">
        <h2>{ctx.scheme?.name ?? ctx.scheme_id}</h2>
        <p className="muted">
          {KIND_NAMES[ctx.kind]}, {LANG_NAMES[ctx.language]}, written by {ownDraft ? "you" : ctx.created_by_name} on {fmt(ctx.created_at)}
        </p>
      </header>
      <div className="review-grid">
        <section className="review-col">
          <h3>Draft</h3>
          <ItemList kind={ctx.kind} items={ctx.items} lang={ctx.language} />
          {ctx.current_approved && (
            <>
              <h3>Currently published</h3>
              <ItemList kind={ctx.kind} items={ctx.current_approved.items} lang={ctx.language} />
              <p className="muted small">Approving this draft replaces it.</p>
            </>
          )}
          {!isDraft && (
            <dl className="review-decision">
              <dt>Decision</dt>
              <dd className={`status-${ctx.status}`}>{ctx.status}</dd>
              {ctx.reviewed_by && <><dt>Reviewed by</dt><dd>{ctx.reviewed_by_name}, {fmt(ctx.reviewed_at)}</dd></>}
              {ctx.review_notes && <><dt>Notes</dt><dd>{ctx.review_notes}</dd></>}
            </dl>
          )}
        </section>
        <section className="review-col">
          <h3>Cited source</h3>
          {ctx.source ? (
            <p className="review-source">
              <a href={ctx.source.url} target="_blank" rel="noopener noreferrer">{ctx.source.title}</a>
              {ctx.source.version && <span className="muted">Version {ctx.source.version}.</span>}
              {!sourceApproved && (
                <span className="review-warn">This source is {ctx.source.review_status}, so the checklist can't be approved yet.</span>
              )}
            </p>
          ) : <p className="error">The cited source is missing.</p>}
          <div className="review-pages">
            {ctx.cited_text.map((c, i) => (
              <div key={i} className="review-page" lang={ctx.source?.language}>
                <p className="review-page-head">
                  {c.section || "Untitled section"}, page {c.pages[0] === c.pages[1] ? c.pages[0] : `${c.pages[0]}–${c.pages[1]}`}
                </p>
                <p className="review-page-text"><HighlightNumbers text={c.text} /></p>
              </div>
            ))}
          </div>
        </section>
      </div>
      {isDraft && (
        <footer className="review-actions">
          <h3>Check before approving</h3>
          <ul className="review-checklist">
            <li>Every item is in the official document, on the page it cites.</li>
            <li>Nothing the document asks for is missing{ctx.kind === "steps" ? ", and the steps are in the right order" : ""}.</li>
            <li>Highlighted numbers match the source exactly.</li>
            <li>No item asks for an Aadhaar number, bank details or a password to be typed into this app.</li>
          </ul>
          <label>
            <span>Notes for the author <small className="muted">(needed if you reject)</small></span>
            <textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
          {ownDraft && <p className="review-warn">You wrote this draft, so another reviewer has to decide on it.</p>}
          <div className="review-buttons">
            <button type="button" className="primary" disabled={busy || ownDraft || !sourceApproved} onClick={() => decide("approved")}>
              Approve and publish
            </button>
            <button type="button" className="danger" disabled={busy || ownDraft || !notes.trim()} onClick={() => decide("rejected")}>
              Reject
            </button>
          </div>
        </footer>
      )}
    </article>
  );
}

export function Checklists({ me, onError }: { me: StaffUser; onError: (e: unknown) => void }) {
  const [filter, setFilter] = useState<SummaryStatus>("draft");
  const [items, setItems] = useState<AdminChecklist[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [schemes, setSchemes] = useState<Scheme[]>([]);
  const [notice, setNotice] = useState("");

  const load = useCallback(() => {
    setItems(null);
    checklistApi.list(filter).then(setItems).catch(onError);
  }, [filter, onError]);
  useEffect(load, [load]);
  useEffect(() => {
    api.schemes("", "en").then(setSchemes).catch(() => setSchemes([]));
  }, []);
  const schemeName = (id: string) => schemes.find((s) => s.id === id)?.name ?? id;

  return (
    <>
      {notice && <p className="admin-notice" role="status">{notice}</p>}
      <div className="admin-layout">
        <aside className="admin-queue">
          <div className="admin-filters" role="tablist" aria-label="Checklist status">
            {FILTERS.map((f) => (
              <button key={f.status} role="tab" aria-selected={filter === f.status}
                onClick={() => { setFilter(f.status); setSelected(null); setCreating(false); }}>
                {f.label}
              </button>
            ))}
          </div>
          <button type="button" className="primary block" onClick={() => { setCreating(true); setSelected(null); setNotice(""); }}>
            Write a checklist
          </button>
          {items === null ? <p className="muted">Loading…</p> : items.length === 0 ? (
            <p className="muted admin-empty">{filter === "draft" ? "Nothing is waiting for review." : "No checklists here yet."}</p>
          ) : (
            <ul className="admin-items">
              {items.map((c) => (
                <li key={c.id}>
                  <button type="button" className={selected === c.id ? "admin-item on" : "admin-item"} aria-current={selected === c.id}
                    onClick={() => { setSelected(c.id); setCreating(false); setNotice(""); }}>
                    <span className="admin-item-scheme">{schemeName(c.scheme_id)}</span>
                    <span className="admin-item-text">{KIND_NAMES[c.kind]}: {c.items.length} item{c.items.length === 1 ? "" : "s"}</span>
                    <span className="admin-item-meta">{LANG_NAMES[c.language]}, by {c.created_by === me.id ? "you" : c.created_by_name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>
        <section className="admin-main" aria-live="polite">
          {creating ? (
            <NewChecklistForm schemes={schemes} onError={onError} onCancel={() => setCreating(false)}
              onCreated={(c) => {
                setCreating(false);
                setNotice("Draft saved. Someone else needs to review it before it appears in the app.");
                if (filter === "draft") load(); else setFilter("draft");
                setSelected(c.id);
              }} />
          ) : selected ? (
            <ChecklistReview key={selected} id={selected} me={me} onError={onError}
              onDecided={(d) => {
                setNotice(d === "approved" ? "Approved. The checklist now shows on the scheme page and answers questions in chat." : "Rejected. The author can write a new draft.");
                setSelected(null);
                load();
              }} />
          ) : (
            <p className="muted admin-placeholder">Pick a checklist on the left to review it against its source pages.</p>
          )}
        </section>
      </div>
    </>
  );
}
