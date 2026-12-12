import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AuthError, generateTemporaryPassword, resetApi, usersApi, type Role, type StaffUser } from "./adminApi";

const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "Never");

function TemporaryPassword({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="temp-pw">
      <code>{value}</code>
      <button type="button" className="chip" onClick={() => navigator.clipboard.writeText(value).then(() => setCopied(true))}>
        {copied ? "Copied" : "Copy"}
      </button>
      <p className="muted small">
        Give this to the person directly, not by email. They'll be asked to replace it when they first sign in.
      </p>
    </div>
  );
}

function AddPerson({ onAdded, onError }: { onAdded: (u: StaffUser, pw: string) => void; onError: (e: unknown) => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const pw = generateTemporaryPassword();
    try {
      onAdded(await usersApi.create({ email: email.trim(), display_name: name.trim(), role, temporary_password: pw }), pw);
      setName("");
      setEmail("");
      setRole("reviewer");
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setError(err instanceof Error ? err.message : "Couldn't add the account.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="people-add" onSubmit={submit}>
      <h3>Add a person</h3>
      <div className="people-add-row">
        <label><span>Name</span><input value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} /></label>
        <label><span>Email</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required maxLength={254} /></label>
        <label>
          <span>Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="reviewer">Reviewer</option>
            <option value="admin">Admin</option>
          </select>
        </label>
        <button type="submit" className="primary" disabled={busy || !name.trim() || !email.trim()}>Add</button>
      </div>
      <p className="muted small">
        Reviewers write and review summaries and sources. Admins can also add people and reset passwords.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

export function People({ me, onError }: { me: StaffUser; onError: (e: unknown) => void }) {
  const [users, setUsers] = useState<StaffUser[] | null>(null);
  const [handover, setHandover] = useState<{ name: string; pw: string } | null>(null);
  const [rowError, setRowError] = useState("");
  const [sentNotice, setSentNotice] = useState("");
  const [canEmail, setCanEmail] = useState(false);
  const [sending, setSending] = useState<string | null>(null);

  useEffect(() => {
    resetApi.options().then((o) => setCanEmail(o.password_reset_by_email)).catch(() => setCanEmail(false));
  }, []);

  const load = useCallback(() => {
    usersApi.list().then(setUsers).catch(onError);
  }, [onError]);
  useEffect(load, [load]);

  async function act(fn: () => Promise<StaffUser>) {
    setRowError("");
    try {
      await fn();
      load();
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setRowError(err instanceof Error ? err.message : "That didn't work.");
    }
  }

  async function emailLink(u: StaffUser) {
    setRowError("");
    setSentNotice("");
    setSending(u.id);
    try {
      setSentNotice(await usersApi.sendResetLink(u.id));
    } catch (err) {
      if (err instanceof AuthError) onError(err);
      else setRowError(err instanceof Error ? err.message : "Couldn't send the link.");
    } finally {
      setSending(null);
    }
  }

  async function reset(u: StaffUser) {
    const pw = generateTemporaryPassword();
    await act(async () => {
      const r = await usersApi.resetPassword(u.id, pw);
      setHandover({ name: u.display_name, pw });
      return r;
    });
  }

  return (
    <div className="people">
      <h2>People</h2>
      <AddPerson
        onError={onError}
        onAdded={(u, pw) => {
          setHandover({ name: u.display_name, pw });
          load();
        }}
      />
      {handover && (
        <div className="admin-notice">
          <p>Temporary password for <strong>{handover.name}</strong>:</p>
          <TemporaryPassword value={handover.pw} />
          <button type="button" className="chip" onClick={() => setHandover(null)}>Done</button>
        </div>
      )}
      {sentNotice && (
        <div className="admin-notice" role="status">
          <p>{sentNotice}</p>
          <button type="button" className="chip" onClick={() => setSentNotice("")}>Done</button>
        </div>
      )}
      {rowError && <p className="error" role="alert">{rowError}</p>}
      {users === null ? (
        <p className="muted">Loading…</p>
      ) : (
        <table className="people-table">
          <thead>
            <tr><th scope="col">Person</th><th scope="col">Role</th><th scope="col">Status</th><th scope="col">Two-factor</th><th scope="col">Last sign-in</th><th scope="col"><span className="sr-only">Actions</span></th></tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const self = u.id === me.id;
              return (
                <tr key={u.id} className={u.is_active ? "" : "inactive"}>
                  <td>
                    <strong>{u.display_name}</strong>{self && <span className="muted"> (you)</span>}
                    <span className="people-email">{u.email}</span>
                  </td>
                  <td>
                    <select
                      aria-label={`Role for ${u.display_name}`}
                      value={u.role}
                      disabled={self}
                      onChange={(e) => act(() => usersApi.update(u.id, { role: e.target.value as Role }))}
                    >
                      <option value="reviewer">Reviewer</option>
                      <option value="admin">Admin</option>
                    </select>
                  </td>
                  <td>
                    {!u.is_active ? "Deactivated" : u.locked ? "Locked (too many attempts)" : u.must_change_password ? "Has temporary password" : "Active"}
                  </td>
                  <td>{u.mfa_enabled ? "On" : u.role === "admin" ? "Not set up yet" : "Off"}</td>
                  <td>{fmt(u.last_login_at)}</td>
                  <td>
                    <div className="people-actions">
                    {canEmail && !self && u.is_active && (
                      <button type="button" className="chip" onClick={() => emailLink(u)} disabled={sending === u.id}>
                        {sending === u.id ? "Sending…" : "Email reset link"}
                      </button>
                    )}
                    <button type="button" className="chip" onClick={() => reset(u)} disabled={!u.is_active}>
                      {canEmail ? "Give temporary password" : "Reset password"}
                    </button>
                    {!self && u.mfa_enabled && (
                      <button
                        type="button"
                        className="chip"
                        onClick={() => {
                          if (window.confirm(`Reset two-factor sign-in for ${u.display_name}? They'll be signed out and must set it up again.`)) {
                            act(() => usersApi.resetTwoFactor(u.id));
                          }
                        }}
                      >
                        Reset two-factor
                      </button>
                    )}
                    {!self && (
                      <button
                        type="button"
                        className={u.is_active ? "chip danger-chip" : "chip"}
                        onClick={() => act(() => usersApi.update(u.id, { is_active: !u.is_active }))}
                      >
                        {u.is_active ? "Deactivate" : "Reactivate"}
                      </button>
                    )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
