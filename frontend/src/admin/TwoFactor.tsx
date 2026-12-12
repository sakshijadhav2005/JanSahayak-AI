import QRCode from "qrcode";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { mfaApi, type Me } from "./adminApi";

/** Six-digit code field tuned for phones and password managers. */
function CodeInput({ value, onChange, recovery }: { value: string; onChange: (v: string) => void; recovery?: boolean }) {
  return recovery ? (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value)}
      autoComplete="off"
      spellCheck={false}
      placeholder="XXXXX-XXXXX"
      className="code-input recovery-input"
      required
      maxLength={20}
    />
  ) : (
    <input
      value={value}
      onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))}
      inputMode="numeric"
      autoComplete="one-time-code"
      pattern="\d{6}"
      placeholder="123456"
      className="code-input"
      required
    />
  );
}

export function RecoveryCodes({ codes, onDone, doneLabel }: { codes: string[]; onDone: () => void; doneLabel: string }) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  const text = codes.join("\n");

  function download() {
    const blob = new Blob([`JanSahayak recovery codes. Each works once.\n\n${text}\n`], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "jansahayak-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <div className="recovery">
      <h2>Save your recovery codes</h2>
      <p className="muted">
        If you lose your phone, each of these codes lets you sign in once. This is the only time they're shown.
        Keep them somewhere safe and offline, like a printed copy or a password manager.
      </p>
      <ol className="recovery-codes">
        {codes.map((c) => <li key={c}><code>{c}</code></li>)}
      </ol>
      <div className="review-buttons">
        <button type="button" className="chip" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          {copied ? "Copied" : "Copy all"}
        </button>
        <button type="button" className="chip" onClick={download}>Download as text file</button>
      </div>
      <label className="check-row">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
        <span>I've saved these codes somewhere safe</span>
      </label>
      <button type="button" className="primary" disabled={!saved} onClick={onDone}>{doneLabel}</button>
    </div>
  );
}

export function TwoFactorSetup({
  me, forced, onDone, onCancel,
}: { me: Me; forced: boolean; onDone: (me: Me) => void; onCancel?: () => void }) {
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ me: Me; recoveryCodes: string[] } | null>(null);
  const started = useRef(false);

  useEffect(() => {
    // Each setup call makes a new secret, so it must run once (React dev mode runs effects twice).
    if (started.current) return;
    started.current = true;
    mfaApi.setup()
      .then(async (s) => {
        setSetup(s);
        // Drawn in the browser: the secret is never sent to a third-party QR service.
        setQr(await QRCode.toDataURL(s.otpauth_uri, { margin: 1, width: 220, color: { dark: "#26142e", light: "#ffffff" } }));
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn't start setup."));
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setDone(await mfaApi.enable(code));
    } catch (err) {
      setCode("");
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <div className={forced ? "admin-signin wide" : ""}>
        <RecoveryCodes codes={done.recoveryCodes} doneLabel="Continue" onDone={() => onDone(done.me)} />
      </div>
    );
  }

  const grouped = setup?.secret.match(/.{1,4}/g)?.join(" ") ?? "";

  return (
    <form className={forced ? "admin-signin wide" : "new-summary"} onSubmit={submit}>
      <h1>{forced ? "Set up two-factor sign-in" : "Turn on two-factor sign-in"}</h1>
      <p className="muted">
        {forced
          ? "Admin accounts need a second step at sign-in: a code from an authenticator app on your phone, such as Google Authenticator or Microsoft Authenticator."
          : "After your password, you'll also enter a code from an authenticator app on your phone."}
      </p>
      <div className="mfa-setup">
        <div className="mfa-qr">
          {qr ? <img src={qr} width={220} height={220} alt="QR code to scan with your authenticator app" /> : <div className="qr-placeholder" />}
        </div>
        <ol className="mfa-steps">
          <li>Open your authenticator app and add an account.</li>
          <li>Scan this QR code. If you can't scan it, type this key instead:
            <code className="mfa-key" aria-label="Setup key">{grouped || "…"}</code>
          </li>
          <li>Enter the 6-digit code the app shows for JanSahayak ({me.email}).</li>
        </ol>
      </div>
      <label className="narrow-field">
        <span>Code from the app</span>
        <CodeInput value={code} onChange={setCode} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || code.length !== 6 || !setup}>Turn on</button>
        {onCancel && <button type="button" className="chip" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

export function TwoFactorVerify({ me, onVerified }: { me: Me; onVerified: (me: Me) => void }) {
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onVerified(await mfaApi.verify(code));
    } catch (err) {
      setCode("");
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="admin-signin" onSubmit={submit}>
      <h1>Enter your code</h1>
      <p className="muted">
        {recovery
          ? "Enter one of the recovery codes you saved when you set up two-factor sign-in. Each code works once."
          : `Open your authenticator app and enter the 6-digit code for JanSahayak (${me.email}).`}
      </p>
      <label>
        <span>{recovery ? "Recovery code" : "Code"}</span>
        <CodeInput key={String(recovery)} value={code} onChange={setCode} recovery={recovery} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" className="primary" disabled={busy || (recovery ? code.trim().length < 10 : code.length !== 6)}>
        Continue
      </button>
      <button type="button" className="link-button" onClick={() => { setRecovery(!recovery); setCode(""); setError(""); }}>
        {recovery ? "Use the authenticator app instead" : "Lost your phone? Use a recovery code"}
      </button>
      <p className="muted small">No phone and no recovery codes? Ask another admin to reset your two-factor sign-in.</p>
    </form>
  );
}

export function NewRecoveryCodes({ onClose }: { onClose: () => void }) {
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      setCodes(await mfaApi.newRecoveryCodes(code));
    } catch (err) {
      setCode("");
      setError(err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }

  if (codes) return <RecoveryCodes codes={codes} doneLabel="Done" onDone={onClose} />;
  return (
    <form className="inline-form" onSubmit={submit}>
      <p className="muted">Making new codes cancels all your old ones. Enter a current code from your app to confirm.</p>
      <label className="narrow-field">
        <span>Code from the app</span>
        <CodeInput value={code} onChange={setCode} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="review-buttons">
        <button type="submit" className="primary" disabled={busy || code.length !== 6}>Make new codes</button>
        <button type="button" className="chip" onClick={onClose}>Cancel</button>
      </div>
    </form>
  );
}
