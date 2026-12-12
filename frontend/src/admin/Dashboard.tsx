import { Fragment, useCallback, useEffect, useState } from "react";
import { AuthError, dashboardApi, type Dashboard as Data, type SourceCheck, type StaffUser } from "./adminApi";
import { HighlightNumbers } from "./SummaryReview";

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "Never");

const CHECK_TEXT: Record<SourceCheck["status"], string> = {
  unchanged: "Matches the official file",
  changed: "Official file changed: register the new version",
  unreachable: "Couldn't reach the official address",
  refused: "Official address no longer gives a usable PDF",
};

function SourceReview({ id, onDone, onError }: { id: string; onDone: (msg: string) => void; onError: (e: unknown) => void }) {
  const [chunks, setChunks] = useState<Awaited<ReturnType<typeof dashboardApi.chunks>> | null>(null);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    dashboardApi.chunks(id).then(setChunks).catch(onError);
  }, [id, onError]);

  async function decide(decision: "approved" | "rejected") {
    setBusy(true);
    try {
      await dashboardApi.reviewSource(id, decision, notes.trim());
      onDone(decision === "approved"
        ? "Source approved. Its text can now be cited, and older versions are replaced."
        : "Source rejected. It won't be cited.");
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  }

  if (!chunks) return <p className="muted">Loading the extracted text…</p>;
  return (
    <div className="source-review">
      <p className="muted small">Check the extracted text against the official PDF: headings, page numbers and every number.</p>
      <div className="review-pages">
        {chunks.map((c) => (
          <div key={c.ordinal} className="review-page">
            <p className="review-page-head">{c.section || "Untitled section"}, page {c.pages[0] === c.pages[1] ? c.pages[0] : `${c.pages[0]}–${c.pages[1]}`}</p>
            <p className="review-page-text"><HighlightNumbers text={c.text} /></p>
          </div>
        ))}
      </div>
      <label>
        <span>Notes <small className="muted">(needed if you reject)</small></span>
        <textarea rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <div className="review-buttons">
        <button type="button" className="primary" disabled={busy} onClick={() => decide("approved")}>Approve source</button>
        <button type="button" className="danger" disabled={busy || !notes.trim()} onClick={() => decide("rejected")}>Reject</button>
      </div>
    </div>
  );
}

export function Dashboard({ me, onError, go }: { me: StaffUser; onError: (e: unknown) => void; go: (view: "summaries" | "checklists" | "rules") => void }) {
  const [data, setData] = useState<Data | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const load = useCallback(() => {
    dashboardApi.get().then(setData).catch(onError);
  }, [onError]);
  useEffect(load, [load]);

  async function runChecks() {
    try {
      setNotice(await dashboardApi.runChecks());
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setNotice(err instanceof Error ? err.message : "Couldn't start the check.");
    }
  }

  if (!data) return <section className="admin-main"><p className="muted">Loading…</p></section>;
  const w = data.waiting;
  const changed = data.sources.filter((s) => s.last_check?.status === "changed").length;
  const fb = data.feedback_30_days;
  const fbTotal = fb.helpful + fb.not_helpful + fb.incorrect;

  return (
    <section className="admin-main dashboard">
      {notice && <p className="admin-notice" role="status">{notice}</p>}
      <h2>Waiting for review</h2>
      <div className="tiles">
        <button type="button" className="tile" onClick={() => document.getElementById("sources")?.scrollIntoView()}>
          <strong>{w.sources}</strong><span>source documents</span>
        </button>
        <button type="button" className="tile" onClick={() => go("summaries")}><strong>{w.summaries}</strong><span>summaries</span></button>
        <button type="button" className="tile" onClick={() => go("checklists")}><strong>{w.checklists}</strong><span>checklists</span></button>
        <button type="button" className="tile" onClick={() => go("rules")}><strong>{w.rules}</strong><span>eligibility rules</span></button>
      </div>
      {changed > 0 && (
        <p className="review-warn">{changed} official document{changed === 1 ? " has" : "s have"} changed since approval. Citizens still see the approved version until the new one is registered and reviewed.</p>
      )}

      <h2>In the app now</h2>
      <p className="muted">
        {data.published.schemes} schemes, {data.published.sources} approved sources, {data.published.summaries} summaries and {data.published.checklists} checklists.
        {" "}Answers rated in the last 30 days: {fbTotal ? `${fb.helpful} helpful, ${fb.not_helpful} not helpful, ${fb.incorrect} marked incorrect` : "none yet"}.
      </p>

      <div className="dashboard-head" id="sources">
        <h2>Source documents</h2>
        {me.role === "admin" && <button type="button" className="chip" onClick={runChecks}>Check official addresses now</button>}
      </div>
      <p className="muted small">Last checked against the official addresses: {fmt(data.last_checked_at)}. Schedule <code>scripts/check_sources.py</code> to run daily.</p>
      {data.sources.length === 0 ? <p className="muted">No source documents yet. Register one with the ingest tool.</p> : (
        <table className="people-table sources-table">
          <thead><tr><th scope="col">Document</th><th scope="col">Status</th><th scope="col">Official address</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {data.sources.map((s) => (
              <Fragment key={s.id}>
                <tr>
                  <td>
                    <strong>{s.title}</strong>
                    <span className="people-email">{s.source_id}{s.version_label && `, version ${s.version_label}`}, {s.page_count} pages</span>
                    {!!s.pages_ocr?.length && <span className="review-warn small">Pages {s.pages_ocr.join(", ")} were read by OCR: check them against the scan.</span>}
                    {!!s.pages_needing_ocr?.length && <span className="muted small"> Pages {s.pages_needing_ocr.join(", ")} had no text and were skipped.</span>}
                  </td>
                  <td>{s.review_status === "pending" ? "Waiting for review" : "Approved"}</td>
                  <td className={s.last_check?.status === "changed" ? "check-changed" : ""}>
                    {s.review_status !== "approved" ? <span className="muted">Checked once approved</span>
                      : s.last_check ? <>{CHECK_TEXT[s.last_check.status]}<span className="people-email">{fmt(s.last_check.checked_at)}{s.last_check.detail && `: ${s.last_check.detail}`}</span></>
                      : <span className="muted">Not checked yet</span>}
                  </td>
                  <td>
                    {s.review_status === "pending" && (
                      <button type="button" className="chip" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>
                        {open === s.id ? "Close" : "Review"}
                      </button>
                    )}
                  </td>
                </tr>
                {open === s.id && (
                  <tr><td colSpan={4}>
                    <SourceReview id={s.id} onError={onError} onDone={(m) => { setNotice(m); setOpen(null); load(); }} />
                  </td></tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
