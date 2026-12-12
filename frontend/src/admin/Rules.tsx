import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { api, type Scheme } from "../api";
import { conditionText, fieldLabel, KNOWN_FIELDS } from "../i18n";
import {
  adminApi, AuthError, rulesApi,
  type AdminRule, type AdminSource, type RuleCondition, type RuleContext, type RuleOperator, type StaffUser, type SummaryStatus,
} from "./adminApi";
import { parsePages } from "./NewSummaryForm";
import { HighlightNumbers } from "./SummaryReview";

const FILTERS: { status: SummaryStatus; label: string }[] = [
  { status: "draft", label: "Waiting for review" },
  { status: "approved", label: "In force" },
  { status: "rejected", label: "Rejected" },
  { status: "superseded", label: "Replaced" },
];
const OPERATORS: { op: RuleOperator; label: string; hint: string }[] = [
  { op: "eq", label: "is", hint: "Maharashtra" },
  { op: "ne", label: "is not", hint: "Maharashtra" },
  { op: "lte", label: "at most", hint: "250000" },
  { op: "lt", label: "less than", hint: "250000" },
  { op: "gte", label: "at least", hint: "18" },
  { op: "gt", label: "more than", hint: "18" },
  { op: "between", label: "between", hint: "18 - 35" },
  { op: "in", label: "one of", hint: "SC, ST, OBC" },
  { op: "not_in", label: "not one of", hint: "SC, ST" },
];
const RULE_ID = /^[A-Z0-9][A-Z0-9-]{2,63}$/;
const FIELD = /^[a-z][a-z0-9_]{1,63}$/;
const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");
const describe = (c: RuleCondition) => conditionText(c, "en");

/** "2,50,000" or "250000" to a number; anything else is not a number. */
function toNumber(raw: string): number | null {
  const s = raw.replace(/[,\s₹]/g, "");
  return s !== "" && /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : null;
}

type Row = { field: string; operator: RuleOperator; value: string };

/** One form row to the condition the API stores, or the reason it can't be. */
function toCondition(r: Row): RuleCondition | string {
  const field = r.field.trim();
  if (!FIELD.test(field)) return "Field names are lower case with underscores, like annual_income.";
  const raw = r.value.trim();
  if (!raw) return "Give a value.";
  if (r.operator === "between") {
    const parts = raw.split(/\s*(?:-|–|\bto\b)\s*/).map(toNumber);
    if (parts.length !== 2 || parts.some((n) => n === null)) return 'Give two numbers, like "18 - 35".';
    const [lo, hi] = parts as number[];
    return lo > hi ? "The first number must be the smaller one." : { field, operator: "between", value: [lo, hi] };
  }
  if (["lt", "lte", "gt", "gte"].includes(r.operator)) {
    const n = toNumber(raw);
    return n === null ? "This comparison needs a number." : { field, operator: r.operator, value: n };
  }
  if (r.operator === "in" || r.operator === "not_in") {
    const items = raw.split(",").map((x) => x.trim()).filter(Boolean);
    if (!items.length) return "List at least one value, separated by commas.";
    return { field, operator: r.operator, value: items.map((x) => toNumber(x) ?? x) };
  }
  return { field, operator: r.operator, value: toNumber(raw) ?? raw };
}

const EMPTY_ROW: Row = { field: "", operator: "eq", value: "" };

function NewRuleForm({
  schemes, onCreated, onCancel, onError,
}: { schemes: Scheme[]; onCreated: (r: AdminRule) => void; onCancel: () => void; onError: (e: unknown) => void }) {
  const [sources, setSources] = useState<AdminSource[]>([]);
  const [schemeId, setSchemeId] = useState("");
  const [ruleId, setRuleId] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [pagesRaw, setPagesRaw] = useState("");
  const [rows, setRows] = useState<Row[]>([{ ...EMPTY_ROW }]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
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

  const parsed = rows.map(toCondition);
  const pages = parsePages(pagesRaw);
  const source = schemeSources.find((s) => s.id === sourceId);
  const pageProblem = !pagesRaw.trim() ? "" : !pages ? 'Pages like "2" or "2-3".'
    : source && pages.some((p) => p > source.page_count) ? `This source has ${source.page_count} pages.` : "";
  const problem =
    (ruleId && !RULE_ID.test(ruleId) ? "Rule IDs are capitals, digits and dashes, at least 3 long, like MH-HOSTEL-INCOME." : "")
    || pageProblem
    || (from && to && from > to ? "The rule can't end before it starts." : "");
  const ready = !problem && RULE_ID.test(ruleId) && !!sourceId && !!pages && parsed.every((c) => typeof c !== "string");

  const setRow = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready || !pages) return;
    setBusy(true);
    setError("");
    try {
      onCreated(await rulesApi.create({
        rule_id: ruleId, scheme_id: schemeId, source_document_id: sourceId, source_pages: pages,
        conditions: parsed as RuleCondition[], effective_from: from || null, effective_to: to || null,
      }));
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setError(err instanceof Error ? err.message : "Couldn't save the draft.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="new-summary" onSubmit={submit}>
      <h2>Write an eligibility rule</h2>
      <p className="muted">
        Copy the conditions exactly as the official document states them. Every condition must hold for a person to
        show as possibly eligible. Another reviewer approves the rule before the eligibility check uses it.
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
          <span>Rule ID</span>
          <input value={ruleId} onChange={(e) => setRuleId(e.target.value.toUpperCase())} placeholder="MH-HOSTEL-INCOME"
            spellCheck={false} autoCapitalize="characters" required />
        </label>
      </div>
      <p className="muted small">To change a rule that's in force, use its rule ID again. That makes a new version, which replaces the old one once approved.</p>
      <div className="new-row">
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
          <span>Pages</span>
          <input value={pagesRaw} onChange={(e) => setPagesRaw(e.target.value)} placeholder="2" inputMode="numeric" required />
        </label>
      </div>

      <fieldset className="rule-conditions">
        <legend>Conditions</legend>
        <datalist id="rule-fields">
          {KNOWN_FIELDS.map((f) => <option key={f} value={f}>{fieldLabel(f, "en")}</option>)}
        </datalist>
        {rows.map((r, i) => {
          const c = parsed[i];
          const hint = OPERATORS.find((o) => o.op === r.operator)?.hint ?? "";
          return (
            <div key={i} className="rule-row">
              <input aria-label={`Condition ${i + 1} field`} list="rule-fields" value={r.field} placeholder="annual_income"
                spellCheck={false} onChange={(e) => setRow(i, { field: e.target.value.toLowerCase() })} />
              <select aria-label={`Condition ${i + 1} comparison`} value={r.operator}
                onChange={(e) => setRow(i, { operator: e.target.value as RuleOperator })}>
                {OPERATORS.map((o) => <option key={o.op} value={o.op}>{o.label}</option>)}
              </select>
              <input aria-label={`Condition ${i + 1} value`} value={r.value} placeholder={hint}
                onChange={(e) => setRow(i, { value: e.target.value })} />
              <button type="button" className="chip" disabled={rows.length === 1} aria-label={`Remove condition ${i + 1}`}
                onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}>Remove</button>
              <small className={typeof c === "string" ? (r.field || r.value ? "error" : "muted") : "muted"}>
                {typeof c === "string" ? (r.field || r.value ? c : "Pick a field, a comparison and a value.") : `Reads as: ${describe(c)}`}
              </small>
            </div>
          );
        })}
        <button type="button" className="chip" disabled={rows.length >= 30} onClick={() => setRows((rs) => [...rs, { ...EMPTY_ROW }])}>
          Add a condition
        </button>
      </fieldset>

      <div className="new-row">
        <label>
          <span>In force from <small className="muted">(optional)</small></span>
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>
          <span>In force until <small className="muted">(optional)</small></span>
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
      </div>
      {problem && <p className="error">{problem}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || !ready}>Save draft for review</button>
        <button type="button" className="chip" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function Conditions({ conditions }: { conditions: RuleCondition[] }) {
  return (
    <ul className="review-items">
      {conditions.map((c, i) => (
        <li key={i}><HighlightNumbers text={describe(c)} /> <code className="muted small">{c.field}</code></li>
      ))}
    </ul>
  );
}

function RuleReview({
  id, me, onError, onDecided,
}: { id: string; me: StaffUser; onError: (e: unknown) => void; onDecided: (d: "approved" | "rejected") => void }) {
  const [ctx, setCtx] = useState<RuleContext | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    rulesApi.get(id).then(setCtx).catch(onError);
  }, [id, onError]);
  if (!ctx) return <p className="muted">Loading…</p>;

  const isDraft = ctx.status === "draft";
  const ownDraft = ctx.created_by === me.id;
  const sourceApproved = ctx.source?.review_status === "approved";
  const fields = new Set(ctx.conditions.map((c) => c.field));
  const overlapping = ctx.other_rules.filter((o) => o.conditions.some((c) => fields.has(c.field)));

  async function decide(decision: "approved" | "rejected") {
    setBusy(true);
    try {
      await rulesApi.review(id, decision, notes.trim());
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
          {ctx.rule_id}, version {ctx.version}
          {ctx.created_by_name && <>, written by {ownDraft ? "you" : ctx.created_by_name}</>} on {fmt(ctx.created_at)}
        </p>
      </header>
      <div className="review-grid">
        <section className="review-col">
          <h3>A person is possibly eligible when all of these hold</h3>
          <Conditions conditions={ctx.conditions} />
          {(ctx.effective_from || ctx.effective_to) && (
            <p className="muted small">
              In force {ctx.effective_from ? `from ${ctx.effective_from}` : ""}{ctx.effective_from && ctx.effective_to ? " " : ""}
              {ctx.effective_to ? `until ${ctx.effective_to}` : ""}.
            </p>
          )}
          {ctx.current_approved && (
            <>
              <h3>Version {ctx.current_approved.version}, in force now</h3>
              <Conditions conditions={ctx.current_approved.conditions} />
              <p className="muted small">Approving this draft replaces it.</p>
            </>
          )}
          {overlapping.length > 0 && (
            <p className="review-warn">
              {overlapping.map((o) => o.rule_id).join(", ")} also {overlapping.length === 1 ? "sets" : "set"} a condition
              on {[...fields].filter((f) => overlapping.some((o) => o.conditions.some((c) => c.field === f))).map((f) => fieldLabel(f, "en").toLowerCase()).join(", ")}.
              If the limits differ, the eligibility check reports conflicting rules instead of a result.
            </p>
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
          <h3>Cited source, page {ctx.source_pages.join(", ")}</h3>
          {ctx.source ? (
            <p className="review-source">
              <a href={ctx.source.url} target="_blank" rel="noopener noreferrer">{ctx.source.title}</a>
              {ctx.source.version && <span className="muted">Version {ctx.source.version}.</span>}
              {!sourceApproved && (
                <span className="review-warn">This source is {ctx.source.review_status}, so the rule can't be approved yet.</span>
              )}
            </p>
          ) : <p className="error">The cited source is missing.</p>}
          <div className="review-pages">
            {ctx.cited_text.length === 0 && <p className="muted">No extracted text on these pages. Open the source to check them.</p>}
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
            <li>Each condition is stated on the cited pages, with the same limit. Check "at most" against "less than".</li>
            <li>No condition the document sets is missing. A missing condition shows people as possibly eligible when they aren't.</li>
            <li>Highlighted numbers match the source exactly, including lakh and crore amounts.</li>
            <li>Values such as state or category names are spelled as people will type them.</li>
          </ul>
          <label>
            <span>Notes for the author <small className="muted">(needed if you reject)</small></span>
            <textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
          {ownDraft && <p className="review-warn">You wrote this rule, so another reviewer has to decide on it.</p>}
          <div className="review-buttons">
            <button type="button" className="primary" disabled={busy || ownDraft || !sourceApproved} onClick={() => decide("approved")}>
              Approve and put in force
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

export function Rules({ me, onError }: { me: StaffUser; onError: (e: unknown) => void }) {
  const [filter, setFilter] = useState<SummaryStatus>("draft");
  const [items, setItems] = useState<AdminRule[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [schemes, setSchemes] = useState<Scheme[]>([]);
  const [notice, setNotice] = useState("");

  const load = useCallback(() => {
    setItems(null);
    rulesApi.list(filter).then(setItems).catch(onError);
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
          <div className="admin-filters" role="tablist" aria-label="Rule status">
            {FILTERS.map((f) => (
              <button key={f.status} role="tab" aria-selected={filter === f.status}
                onClick={() => { setFilter(f.status); setSelected(null); setCreating(false); }}>
                {f.label}
              </button>
            ))}
          </div>
          <button type="button" className="primary block" onClick={() => { setCreating(true); setSelected(null); setNotice(""); }}>
            Write a rule
          </button>
          {items === null ? <p className="muted">Loading…</p> : items.length === 0 ? (
            <p className="muted admin-empty">{filter === "draft" ? "Nothing is waiting for review." : "No rules here yet."}</p>
          ) : (
            <ul className="admin-items">
              {items.map((r) => (
                <li key={r.id}>
                  <button type="button" className={selected === r.id ? "admin-item on" : "admin-item"} aria-current={selected === r.id}
                    onClick={() => { setSelected(r.id); setCreating(false); setNotice(""); }}>
                    <span className="admin-item-scheme">{schemeName(r.scheme_id)}</span>
                    <span className="admin-item-text">{r.conditions.map(describe).join("; ")}</span>
                    <span className="admin-item-meta">
                      {r.rule_id} v{r.version}{r.created_by_name ? `, by ${r.created_by === me.id ? "you" : r.created_by_name}` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>
        <section className="admin-main" aria-live="polite">
          {creating ? (
            <NewRuleForm schemes={schemes} onError={onError} onCancel={() => setCreating(false)}
              onCreated={(r) => {
                setCreating(false);
                setNotice("Draft saved. Someone else needs to review it before the eligibility check uses it.");
                if (filter === "draft") load(); else setFilter("draft");
                setSelected(r.id);
              }} />
          ) : selected ? (
            <RuleReview key={selected} id={selected} me={me} onError={onError}
              onDecided={(d) => {
                setNotice(d === "approved"
                  ? "Approved. The eligibility check now uses this rule, and any earlier version is replaced."
                  : "Rejected. The author can write a new version.");
                setSelected(null);
                load();
              }} />
          ) : (
            <p className="muted admin-placeholder">Pick a rule on the left to check it against its source pages.</p>
          )}
        </section>
      </div>
    </>
  );
}
