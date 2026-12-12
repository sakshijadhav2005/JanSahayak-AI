import { useEffect, useState, type FormEvent } from "react";
import { authApi, resetApi, type Me } from "./adminApi";

export function SignIn({ onSignedIn, message }: { onSignedIn: (u: Me) => void; message?: string }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(message ?? "");
  const [busy, setBusy] = useState(false);
  const [canReset, setCanReset] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [sso, setSso] = useState<string | null>(null);
  const [passwordLogin, setPasswordLogin] = useState(true);

  useEffect(() => {
    resetApi.options().then((o) => {
      setCanReset(o.password_reset_by_email);
      setSso(o.sso?.label ?? null);
      setPasswordLogin(o.password_login);
    }).catch(() => setCanReset(false));
  }, []);

  if (forgot) return <ForgotPassword initialEmail={email} onBack={() => setForgot(false)} />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSignedIn(await authApi.login(email.trim(), password));
    } catch (err) {
      setPassword("");
      setError(err instanceof Error ? err.message : "Couldn't sign in.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="admin-signin" onSubmit={submit}>
      <h1>JanSahayak staff sign-in</h1>
      <p className="muted">For reviewers and admins. Citizens don't need an account.</p>
      {sso && (
        <>
          {/* A full-page navigation: the provider's sign-in page can't run inside this app. */}
          <a className="primary sso-button" href="/api/v1/auth/oidc/start">{sso}</a>
          {passwordLogin && <p className="or-divider"><span>or with a password</span></p>}
        </>
      )}
      {!passwordLogin ? (
        error ? <p className="error" role="alert">{error}</p> : null
      ) : (<>
      <label>
        <span>Email</span>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required maxLength={254} />
      </label>
      <label>
        <span>Password</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required maxLength={256} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy || !email.trim() || !password}>Sign in</button>
      {canReset
        ? <button type="button" className="link-button" onClick={() => setForgot(true)}>Forgot your password?</button>
        : <p className="muted small">Forgot your password? Ask an admin to reset it.</p>}
      </>)}
    </form>
  );
}

function ForgotPassword({ initialEmail, onBack }: { initialEmail: string; onBack: () => void }) {
  const [email, setEmail] = useState(initialEmail);
  const [sent, setSent] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setSent(await resetApi.request(email.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't send the link.");
    } finally {
      setBusy(false);
    }
  }

  if (sent) {
    return (
      <div className="admin-signin">
        <h1>Check your email</h1>
        <p role="status">{sent}</p>
        <p className="muted">The link works once and runs out after a short time. If nothing arrives in a few minutes, ask an admin to reset your password.</p>
        <button type="button" className="chip" onClick={onBack}>Back to sign-in</button>
      </div>
    );
  }

  return (
    <form className="admin-signin" onSubmit={submit}>
      <h1>Reset your password</h1>
      <p className="muted">Enter the email you sign in with. We'll send a link to choose a new password.</p>
      <label>
        <span>Email</span>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required maxLength={254} autoFocus />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy || !email.trim()}>Send reset link</button>
      <button type="button" className="link-button" onClick={onBack}>Back to sign-in</button>
    </form>
  );
}

export function ResetPassword({ token, onDone }: { token: string; onDone: () => void }) {
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const mismatch = repeat !== "" && repeat !== next;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError("");
    try {
      await resetApi.confirm(token, next);
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't change the password.");
    } finally {
      setBusy(false);
    }
  }

  if (!token) {
    return (
      <div className="admin-signin">
        <h1>Reset link incomplete</h1>
        <p className="muted">Open the link from the email again, or ask for a new one from the sign-in page.</p>
        <button type="button" className="primary" onClick={onDone}>Go to sign-in</button>
      </div>
    );
  }

  if (done) {
    return (
      <div className="admin-signin">
        <h1>Password changed</h1>
        <p role="status">You've been signed out on every device. Sign in with your new password.</p>
        <p className="muted">If you use two-factor sign-in, you'll still need a code from your authenticator app.</p>
        <button type="button" className="primary" onClick={onDone}>Go to sign-in</button>
      </div>
    );
  }

  return (
    <form className="admin-signin" onSubmit={submit}>
      <h1>Choose a new password</h1>
      <label>
        <span>New password</span>
        <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required minLength={12} maxLength={256} autoFocus />
        <small className="muted">At least 12 characters. A short sentence works well.</small>
      </label>
      <label>
        <span>Repeat new password</span>
        <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" required aria-invalid={mismatch} />
        {mismatch && <small className="error">The passwords don't match.</small>}
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy || next.length < 12 || mismatch || !repeat}>Save new password</button>
      <button type="button" className="link-button" onClick={onDone}>Back to sign-in</button>
    </form>
  );
}

export function ChangePassword({
  user, forced, onDone, onCancel,
}: { user: Me; forced: boolean; onDone: (u: Me) => void; onCancel?: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const mismatch = repeat !== "" && repeat !== next;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch) return;
    setBusy(true);
    setError("");
    try {
      onDone(await authApi.changePassword(current, next));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't change the password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className={forced ? "admin-signin" : "new-summary"} onSubmit={submit}>
      <h1>{forced ? "Choose your own password" : "Change password"}</h1>
      <p className="muted">
        {forced
          ? `Signed in as ${user.email} with a temporary password. Set your own before you continue.`
          : "Changing it signs you out on every other device."}
      </p>
      <input type="email" value={user.email} autoComplete="username" readOnly hidden />
      <label>
        <span>{forced ? "Temporary password" : "Current password"}</span>
        <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" required />
      </label>
      <label>
        <span>New password</span>
        <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" required minLength={12} maxLength={256} />
        <small className="muted">At least 12 characters. A short sentence works well.</small>
      </label>
      <label>
        <span>Repeat new password</span>
        <input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" required aria-invalid={mismatch} />
        {mismatch && <small className="error">The passwords don't match.</small>}
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || !current || next.length < 12 || mismatch || !repeat}>
          Save new password
        </button>
        {onCancel && <button type="button" className="chip" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}
