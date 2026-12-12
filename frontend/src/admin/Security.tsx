import { useState } from "react";
import { ChangePassword } from "./Account";
import type { Me } from "./adminApi";
import { NewRecoveryCodes, TwoFactorSetup } from "./TwoFactor";

export function Security({ me, onChanged }: { me: Me; onChanged: (me: Me) => void }) {
  const [panel, setPanel] = useState<"none" | "password" | "setup" | "codes">("none");

  return (
    <div className="security">
      <h2>Security</h2>

      <section className="security-block">
        <div className="security-row">
          <div>
            <h3>Password</h3>
            <p className="muted">Changing it signs you out on every other device.</p>
          </div>
          {panel !== "password" && <button type="button" className="chip" onClick={() => setPanel("password")}>Change password</button>}
        </div>
        {panel === "password" && (
          <ChangePassword user={me} forced={false} onDone={(u) => { onChanged(u); setPanel("none"); }} onCancel={() => setPanel("none")} />
        )}
      </section>

      <section className="security-block">
        <div className="security-row">
          <div>
            <h3>Two-factor sign-in</h3>
            {me.mfa.enabled ? (
              <p className="muted">
                On. {me.mfa.recovery_codes_left} recovery code{me.mfa.recovery_codes_left === 1 ? "" : "s"} left.
                {me.mfa.recovery_codes_left <= 3 && " Make new ones soon."}
              </p>
            ) : (
              <p className="muted">Off. Turning it on protects your account if your password leaks.</p>
            )}
          </div>
          {me.mfa.enabled
            ? panel !== "codes" && <button type="button" className="chip" onClick={() => setPanel("codes")}>Make new recovery codes</button>
            : panel !== "setup" && <button type="button" className="chip" onClick={() => setPanel("setup")}>Turn on</button>}
        </div>
        {panel === "codes" && <NewRecoveryCodes onClose={() => setPanel("none")} />}
        {panel === "setup" && (
          <TwoFactorSetup me={me} forced={false} onDone={(u) => { onChanged(u); setPanel("none"); }} onCancel={() => setPanel("none")} />
        )}
        <p className="muted small">
          Lost your phone? Sign in with a recovery code, or ask another admin to reset your two-factor sign-in.
        </p>
      </section>
    </div>
  );
}
