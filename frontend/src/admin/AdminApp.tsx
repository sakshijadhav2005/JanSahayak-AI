import { useCallback, useEffect, useState } from "react";
import { api, type Scheme } from "../api";
import { ChangePassword, ResetPassword, SignIn } from "./Account";
import {
  adminApi, authApi, AuthError, LANG_NAMES, MfaRequired, PasswordChangeRequired,
  type AdminSummary, type Me, type StaffUser, type SummaryStatus,
} from "./adminApi";
import { NewSummaryForm } from "./NewSummaryForm";
import { Checklists } from "./Checklists";
import { Rules } from "./Rules";
import { Dashboard } from "./Dashboard";
import { People } from "./People";
import { Security } from "./Security";
import { TwoFactorSetup, TwoFactorVerify } from "./TwoFactor";
import { SummaryReview } from "./SummaryReview";

const FILTERS: { status: SummaryStatus; label: string }[] = [
  { status: "draft", label: "Waiting for review" },
  { status: "approved", label: "Published" },
  { status: "rejected", label: "Rejected" },
  { status: "superseded", label: "Replaced" },
];

type View = "dashboard" | "summaries" | "checklists" | "rules" | "people" | "security";

function Summaries({ me, onError }: { me: StaffUser; onError: (e: unknown) => void }) {
  const [filter, setFilter] = useState<SummaryStatus>("draft");
  const [items, setItems] = useState<AdminSummary[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [schemes, setSchemes] = useState<Scheme[]>([]);
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setItems(null);
    try {
      setItems(await adminApi.summaries(filter));
    } catch (err) {
      onError(err);
    }
  }, [filter, onError]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    api.schemes("", "en").then(setSchemes).catch(() => setSchemes([]));
  }, []);

  const schemeName = (id: string) => schemes.find((s) => s.id === id)?.name ?? id;

  return (
    <>
      {notice && <p className="admin-notice" role="status">{notice}</p>}
      <div className="admin-layout">
        <aside className="admin-queue">
          <div className="admin-filters" role="tablist" aria-label="Summary status">
            {FILTERS.map((f) => (
              <button
                key={f.status}
                role="tab"
                aria-selected={filter === f.status}
                onClick={() => { setFilter(f.status); setSelected(null); setCreating(false); }}
              >
                {f.label}
              </button>
            ))}
          </div>
          <button type="button" className="primary block" onClick={() => { setCreating(true); setSelected(null); setNotice(""); }}>
            Write a summary
          </button>
          {items === null ? (
            <p className="muted">Loading…</p>
          ) : items.length === 0 ? (
            <p className="muted admin-empty">{filter === "draft" ? "Nothing is waiting for review." : "No summaries here yet."}</p>
          ) : (
            <ul className="admin-items">
              {items.map((s) => (
                <li key={s.id}>
                  <button
                    type="button"
                    className={selected === s.id ? "admin-item on" : "admin-item"}
                    aria-current={selected === s.id}
                    onClick={() => { setSelected(s.id); setCreating(false); setNotice(""); }}
                  >
                    <span className="admin-item-scheme">{schemeName(s.scheme_id)}</span>
                    <span className="admin-item-text" lang={s.language}>{s.text}</span>
                    <span className="admin-item-meta">
                      {LANG_NAMES[s.language]}, by {s.created_by === me.id ? "you" : s.created_by_name}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="admin-main" aria-live="polite">
          {creating ? (
            <NewSummaryForm
              schemes={schemes}
              onError={onError}
              onCreated={(s) => {
                setCreating(false);
                setNotice("Draft saved. Someone else needs to review it before it appears in the app.");
                if (filter === "draft") load();
                else setFilter("draft");
                setSelected(s.id);
              }}
              onCancel={() => setCreating(false)}
            />
          ) : selected ? (
            <SummaryReview
              key={selected}
              id={selected}
              me={me}
              onError={onError}
              onDecided={(decision) => {
                setNotice(decision === "approved"
                  ? "Approved. The summary now shows on scheme cards."
                  : "Rejected. The author can write a new draft.");
                setSelected(null);
                load();
              }}
            />
          ) : (
            <p className="muted admin-placeholder">Pick a summary on the left to review it against its source pages.</p>
          )}
        </section>
      </div>
    </>
  );
}

/** The token from an emailed link (#/admin/reset/TOKEN); "" = reset page without a token. */
function readResetToken(): string | null {
  const m = window.location.hash.match(/^#\/admin\/reset(?:\/([^/?#]*))?$/);
  return m ? m[1] ?? "" : null;
}

const SIGNIN_ERRORS: Record<string, string> = {
  not_configured: "Sign-in through your department account isn't set up on this server.",
  cancelled: "Sign-in was cancelled at your department's sign-in page.",
  expired: "That sign-in attempt expired or was already used. Try again.",
  unavailable: "Your department's sign-in service didn't respond. Try again in a few minutes.",
  no_account: "There's no active JanSahayak staff account for that email. Ask an admin to add you.",
  locked: "This account is locked after too many attempts. Try again in 15 minutes.",
  failed: "Sign-in through your department account didn't work. Try again, or ask an admin.",
};

/** A reason sent back from the identity provider's callback (#/admin/signin-error/CODE). */
function readSigninError(): string {
  const m = window.location.hash.match(/^#\/admin\/signin-error\/([a-z_]+)$/);
  return m ? SIGNIN_ERRORS[m[1]] ?? SIGNIN_ERRORS.failed : "";
}

export function AdminApp() {
  const [resetToken, setResetToken] = useState(readResetToken);
  useEffect(() => {
    // Keep the token in memory only: take it out of the address bar and the back-button history.
    if (resetToken) window.history.replaceState(null, "", "#/admin/reset");
  }, [resetToken]);
  if (resetToken !== null) {
    return (
      <div className="admin">
        <ResetPassword token={resetToken} onDone={() => { window.location.hash = "#/admin"; setResetToken(null); }} />
      </div>
    );
  }
  return <StaffApp />;
}

function StaffApp() {
  // undefined = still checking for an existing session; null = signed out
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [view, setView] = useState<View>("dashboard");
  const [error, setError] = useState(readSigninError);
  useEffect(() => {
    if (window.location.hash.startsWith("#/admin/signin-error/")) window.history.replaceState(null, "", "#/admin");
  }, []);

  useEffect(() => {
    authApi.me().then(setMe).catch(() => setMe(null));
  }, []);

  useEffect(() => {
    document.title = me ? "JanSahayak staff" : "JanSahayak staff sign-in";
  }, [me]);

  const handle = useCallback((err: unknown) => {
    if (err instanceof AuthError) {
      setMe(null);
      setError(err.message);
    } else if (err instanceof PasswordChangeRequired || err instanceof MfaRequired) {
      // The server says this session needs another step; reload the session state to show it.
      authApi.me().then(setMe).catch(() => setMe(null));
    } else {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    }
  }, []);

  async function signOut() {
    await authApi.logout().catch(() => undefined);
    setMe(null);
    setError("");
    setView("dashboard");
  }

  if (me === undefined) return <div className="admin"><p className="muted">Loading…</p></div>;

  if (me === null) {
    return (
      <div className="admin">
        <SignIn key={error} message={error} onSignedIn={(u) => { setError(""); setMe(u); }} />
      </div>
    );
  }

  // Order matters: an enrolled person proves the second factor before anything else (even a
  // password change); a temporary password is replaced next; an admin without two-factor sets it up.
  let gate = null;
  if (me.mfa.enabled && !me.mfa.verified) gate = <TwoFactorVerify me={me} onVerified={setMe} />;
  else if (me.must_change_password) gate = <ChangePassword user={me} forced onDone={setMe} />;
  else if (me.mfa.required && !me.mfa.enabled && !me.mfa.verified) gate = <TwoFactorSetup me={me} forced onDone={setMe} />;
  if (gate) {
    return (
      <div className="admin">
        {gate}
        <p className="admin-signout-alt"><button type="button" className="chip" onClick={signOut}>Sign out</button></p>
      </div>
    );
  }

  return (
    <div className="admin">
      <header className="admin-bar">
        <nav className="admin-nav" aria-label="Staff">
          <button type="button" aria-current={view === "dashboard" ? "page" : undefined} onClick={() => setView("dashboard")}>
            Overview
          </button>
          <button type="button" aria-current={view === "summaries" ? "page" : undefined} onClick={() => setView("summaries")}>
            Scheme summaries
          </button>
          <button type="button" aria-current={view === "checklists" ? "page" : undefined} onClick={() => setView("checklists")}>
            Checklists
          </button>
          <button type="button" aria-current={view === "rules" ? "page" : undefined} onClick={() => setView("rules")}>
            Eligibility rules
          </button>
          {me.role === "admin" && (
            <button type="button" aria-current={view === "people" ? "page" : undefined} onClick={() => setView("people")}>
              People
            </button>
          )}
        </nav>
        <span className="admin-me">
          <strong>{me.display_name}</strong> <span className="role-tag">{me.role === "admin" ? "Admin" : "Reviewer"}</span>
        </span>
        <button type="button" className="chip" aria-current={view === "security" ? "page" : undefined} onClick={() => setView("security")}>
          Security
        </button>
        <button type="button" className="chip" onClick={signOut}>Sign out</button>
      </header>

      {error && <p className="error admin-flash" role="alert">{error}</p>}

      {view === "dashboard" && <Dashboard me={me} onError={handle} go={setView} />}
      {view === "summaries" && <Summaries me={me} onError={handle} />}
      {view === "checklists" && <Checklists me={me} onError={handle} />}
      {view === "rules" && <Rules me={me} onError={handle} />}
      {view === "people" && me.role === "admin" && (
        <section className="admin-main"><People me={me} onError={handle} /></section>
      )}
      {view === "security" && (
        <section className="admin-main"><Security me={me} onChanged={setMe} /></section>
      )}
    </div>
  );
}
