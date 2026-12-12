import { Fragment, useEffect, useState } from "react";
import { adminApi, LANG_NAMES, type StaffUser, type SummaryContext } from "./adminApi";

const NUMBER = /([\d०-९][\d०-९,]*(?:\.\d+)?)/g;

/** Wraps numbers in <mark> so reviewers can match amounts, ages and dates by eye. */
export function HighlightNumbers({ text }: { text: string }) {
  const parts = text.split(NUMBER);
  return (
    <>
      {parts.map((p, i) => (i % 2 === 1 ? <mark key={i}>{p}</mark> : <Fragment key={i}>{p}</Fragment>))}
    </>
  );
}

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");

export function SummaryReview({
  id, me, onError, onDecided,
}: { id: string; me: StaffUser; onError: (e: unknown) => void; onDecided: (d: "approved" | "rejected") => void }) {
  const [ctx, setCtx] = useState<SummaryContext | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    adminApi.summary(id).then(setCtx).catch(onError);
  }, [id, onError]);

  if (!ctx) return <p className="muted">Loading…</p>;

  const isDraft = ctx.status === "draft";
  const ownDraft = ctx.created_by === me.id;
  const sourceApproved = ctx.source?.review_status === "approved";
  const canApprove = isDraft && !ownDraft && sourceApproved;

  async function decide(decision: "approved" | "rejected") {
    if (decision === "rejected" && !notes.trim()) return;
    setBusy(true);
    try {
      await adminApi.review(id, decision, notes.trim());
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
          {LANG_NAMES[ctx.language]} summary, written by {ownDraft ? "you" : ctx.created_by_name} on {fmt(ctx.created_at)}
        </p>
      </header>

      <div className="review-grid">
        <section className="review-col">
          <h3>Summary for the card</h3>
          <blockquote className="review-draft" lang={ctx.language}>
            <HighlightNumbers text={ctx.text} />
          </blockquote>
          <p className="muted small">{ctx.text.length} of 240 characters</p>

          {ctx.current_approved && (
            <>
              <h3>Currently published</h3>
              <blockquote className="review-current" lang={ctx.language}>
                <HighlightNumbers text={ctx.current_approved.text} />
              </blockquote>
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
              <span className="muted">
                {ctx.source.version && <>Version {ctx.source.version}. </>}
                Page{ctx.source_pages.length > 1 ? "s" : ""} {ctx.source_pages.join(", ")}.
              </span>
              {!sourceApproved && (
                <span className="review-warn">This source is {ctx.source.review_status}, so the summary can't be approved yet.</span>
              )}
            </p>
          ) : (
            <p className="error">The cited source is missing.</p>
          )}
          <div className="review-pages">
            {ctx.cited_text.length === 0 ? (
              <p className="muted">No extracted text on the cited pages.</p>
            ) : (
              ctx.cited_text.map((c, i) => (
                <div key={i} className="review-page" lang={ctx.source?.language}>
                  <p className="review-page-head">
                    {c.section || "Untitled section"}, page {c.pages[0] === c.pages[1] ? c.pages[0] : `${c.pages[0]}–${c.pages[1]}`}
                  </p>
                  <p className="review-page-text"><HighlightNumbers text={c.text} /></p>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {isDraft && (
        <footer className="review-actions">
          <h3>Check before approving</h3>
          <ul className="review-checklist">
            <li>Every fact in the summary is stated on the cited pages.</li>
            <li>Highlighted numbers match the source exactly.</li>
            <li>It doesn't promise eligibility or approval.</li>
            <li>The wording is plain and the meaning is right in {LANG_NAMES[ctx.language]}.</li>
          </ul>
          <label>
            <span>Notes for the author{" "}<small className="muted">(needed if you reject)</small></span>
            <textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
          {ownDraft && <p className="review-warn">You wrote this draft, so another reviewer has to decide on it.</p>}
          <div className="review-buttons">
            <button type="button" className="primary" disabled={busy || !canApprove} onClick={() => decide("approved")}>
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
