import { useEffect, useState, type FormEvent } from "react";
import { api, type EligibilityResponse, type FieldSpec } from "../api";
import { fieldLabel, useLang, useT } from "../i18n";
import { CitationList } from "./CitationList";

const STATUS_CLASS: Record<string, string> = {
  POTENTIALLY_MATCHED: "result-potential",
  NOT_MATCHED: "result-no",
};

export function EligibilityWizard({ schemeId }: { schemeId: string }) {
  const lang = useLang();
  const t = useT();
  const [fields, setFields] = useState<FieldSpec[] | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<EligibilityResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setFields(null);
    setValues({});
    setResult(null);
    api.fields(schemeId).then(setFields).catch(() => setError(t("error")));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schemeId]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const facts: Record<string, string | number | null> = {};
    for (const f of fields ?? []) {
      const raw = (values[f.field] ?? "").trim();
      facts[f.field] = raw === "" ? null : f.type === "number" ? Number(raw) : raw;
    }
    try {
      setResult(await api.evaluate({ scheme_id: schemeId, facts, language: lang }));
      setError("");
    } catch {
      setError(t("error"));
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (fields === null) return <p className="muted">{t("loading")}</p>;
  if (fields.length === 0) return <p className="muted">{t("noRules")}</p>;

  return (
    <div className="wizard">
      <form onSubmit={submit} className="fields">
        <p className="muted">{t("notSure")}</p>
        {fields.map((f) => (
          <label key={f.field}>
            <span>{fieldLabel(f.field, lang)}</span>
            {f.options ? (
              <select value={values[f.field] ?? ""} onChange={(e) => setValues({ ...values, [f.field]: e.target.value })}>
                <option value="">—</option>
                {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
              </select>
            ) : (
              <input
                type={f.type === "number" ? "number" : "text"}
                inputMode={f.type === "number" ? "numeric" : undefined}
                min={f.type === "number" ? 0 : undefined}
                value={values[f.field] ?? ""}
                onChange={(e) => setValues({ ...values, [f.field]: e.target.value })}
              />
            )}
          </label>
        ))}
        <button type="submit" className="primary">{t("check")}</button>
      </form>

      {result && (
        <section className={`result ${STATUS_CLASS[result.status] ?? "result-info"}`} aria-live="polite">
          <p className="result-summary">{result.summary}</p>
          <ul className="conditions">
            {result.rules.flatMap((r) =>
              r.conditions.map((c) => (
                <li key={`${r.rule_id}-${c.field}`} className={`cond cond-${c.status}`}>
                  <span>{fieldLabel(c.field, lang)}</span>
                  <span className="cond-state">{t(c.status)}</span>
                </li>
              )),
            )}
          </ul>
          <CitationList citations={result.sources} />
          <p className="disclaimer">{result.disclaimer}</p>
        </section>
      )}
    </div>
  );
}
