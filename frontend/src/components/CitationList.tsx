import type { Citation } from "../api";
import { useT } from "../i18n";
import { IconExternal } from "./Icons";

export function CitationList({ citations }: { citations: Citation[] }) {
  const t = useT();
  if (!citations.length) return null;
  return (
    <section className="citations" aria-label={t("sources")}>
      <h3>{t("sources")}</h3>
      <ol>
        {citations.map((c, i) => (
          <li key={`${c.source_id}-${c.pages}-${i}`}>
            <details>
              <summary>
                {c.marker && <span className="marker">{c.marker}</span>}
                <span className="cite-title">{c.title}</span>
                <span className="cite-page">
                  {t("page")} {c.pages}
                  {c.section ? `, ${c.section}` : ""}
                </span>
              </summary>
              {c.quote && <blockquote>{c.quote}</blockquote>}
              <SourceMeta c={c} />
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function SourceMeta({ c }: { c: Citation }) {
  const t = useT();
  return (
    <dl className="source-meta">
      <div><dt className="sr-only">Publisher</dt><dd>{c.publisher}</dd></div>
      {c.version && <div><dt>{t("version")}</dt><dd>{c.version}</dd></div>}
      {c.effective_from && <div><dt>{t("effective")}</dt><dd>{c.effective_from}</dd></div>}
      <div>
        <dd>
          <a href={c.url} target="_blank" rel="noopener noreferrer">
            {t("openSource")} <IconExternal size={14} />
          </a>
        </dd>
      </div>
    </dl>
  );
}
