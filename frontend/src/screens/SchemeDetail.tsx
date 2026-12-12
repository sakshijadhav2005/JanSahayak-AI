import { useEffect, useRef, useState } from "react";
import { api, type Checklist, type Scheme, type SectionItem, type SectionKind } from "../api";
import { Accordion } from "../components/Accordion";
import { SourceMeta } from "../components/CitationList";
import { EligibilityWizard } from "../components/EligibilityWizard";
import { IconBack, IconBell, IconCheckBadge, IconExternal, IconHeart, IconShare } from "../components/Icons";
import { useLang, useT, type StringKey } from "../i18n";
import { goBack, markSeen, useSaved } from "../lib";
import { useSchemeAlert } from "../alerts";

const SECTIONS: { kind: SectionKind; label: StringKey }[] = [
  { kind: "about", label: "about" },
  { kind: "eligibility", label: "eligibility" },
  { kind: "documents", label: "documents" },
  { kind: "application", label: "application" },
];

function SectionBody({ schemeId, kind }: { schemeId: string; kind: SectionKind }) {
  const t = useT();
  const [items, setItems] = useState<SectionItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api.section(schemeId, kind).then(setItems).catch(() => setFailed(true));
  }, [schemeId, kind]);

  if (failed) return <p className="error">{t("error")}</p>;
  if (items === null) return <p className="muted">{t("loading")}</p>;
  if (items.length === 0) return <p className="muted">{t("sectionEmpty")}</p>;
  return (
    <div className="section-items">
      {items.map((it, i) => (
        <article key={i} className="section-item" lang={it.language}>
          <h3>{it.section}</h3>
          <p className="section-text">{it.text}</p>
          <p className="section-cite">
            {it.title}, {t("page")} {it.pages}
          </p>
          <SourceMeta c={it} />
        </article>
      ))}
    </div>
  );
}

const CHECKLIST_FOR: Partial<Record<SectionKind, Checklist["kind"]>> = { documents: "documents", application: "steps" };

/** A reviewed checklist when one is published, with the quoted official text one tap away;
 * otherwise just the quoted official text. */
function ChecklistOrSection({ schemeId, kind }: { schemeId: string; kind: SectionKind }) {
  const t = useT();
  const lang = useLang();
  const listKind = CHECKLIST_FOR[kind];
  const [list, setList] = useState<Checklist | null | undefined>(listKind ? undefined : null);
  useEffect(() => {
    if (listKind) api.checklist(schemeId, listKind, lang).then(setList).catch(() => setList(null));
  }, [schemeId, listKind, lang]);

  if (list === undefined) return <p className="muted">{t("loading")}</p>;
  if (!list) return <SectionBody schemeId={schemeId} kind={kind} />;
  const pages = [...new Set(list.items.flatMap((i) => i.pages))].sort((a, b) => a - b).join(", ");
  const Items = list.kind === "steps" ? "ol" : "ul";
  return (
    <div className="checklist" lang={list.language}>
      <p className="checklist-note"><IconCheckBadge /> {t("checklistReviewed")}</p>
      <Items className={`checklist-items ${list.kind}`}>
        {list.items.map((it, i) => <li key={i}>{it.text}</li>)}
      </Items>
      <p className="section-cite">{list.source.title}, {t("page")} {pages}</p>
      <details className="official-text">
        <summary>{t("showOfficialText")}</summary>
        <SectionBody schemeId={schemeId} kind={kind} />
      </details>
    </div>
  );
}

export function SchemeDetail({ schemeId, startWithCheck }: { schemeId: string; startWithCheck: boolean }) {
  const t = useT();
  const lang = useLang();
  const { isSaved, toggle } = useSaved();
  const [scheme, setScheme] = useState<Scheme | null>(null);
  const [missing, setMissing] = useState(false);
  const [open, setOpen] = useState<Set<string>>(() => new Set([startWithCheck ? "eligibility" : "about"]));
  const [checking, setChecking] = useState(startWithCheck);
  const [toast, setToast] = useState("");
  const eligRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.scheme(schemeId, lang).then((sc) => {
      setScheme(sc);
      markSeen(sc.id);  // opening it clears the "Updated" badge
    }).catch(() => setMissing(true));
  }, [schemeId, lang]);

  useEffect(() => {
    if (startWithCheck) eligRef.current?.scrollIntoView({ block: "start" });
  }, [startWithCheck, scheme]);

  const toggleSection = (k: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      next.has(k) ? next.delete(k) : next.add(k);
      return next;
    });

  function startCheck() {
    setOpen((prev) => new Set(prev).add("eligibility"));
    setChecking(true);
    requestAnimationFrame(() => eligRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  async function share() {
    const url = window.location.href.replace(/\/check$/, "");
    if (navigator.share) {
      await navigator.share({ title: scheme?.name, url }).catch(() => undefined);
    } else {
      await navigator.clipboard.writeText(url);
      setToast(t("linkCopied"));
      setTimeout(() => setToast(""), 2200);
    }
  }

  if (missing) return <div className="screen"><p className="error">{t("error")}</p></div>;
  const saved = isSaved(schemeId);

  return (
    <div className="detail">
      <header className="detail-hero">
        <div className="hero-actions">
          <button type="button" className="hero-btn" aria-label={t("back")} onClick={goBack}><IconBack size={20} /></button>
          <span className="hero-right">
            <button type="button" className="hero-btn pill" onClick={share}><IconShare size={17} /> {t("share")}</button>
            <button
              type="button"
              className={saved ? "hero-btn heart on" : "hero-btn heart"}
              aria-pressed={saved}
              aria-label={saved ? t("unsave") : t("save")}
              onClick={() => toggle(schemeId)}
            >
              <IconHeart size={19} filled={saved} />
            </button>
          </span>
        </div>
        <h1>{scheme?.name ?? t("loading")}</h1>
        {scheme && (
          <div className="hero-line">
            {scheme.summary ? (
              <>
                <p lang={scheme.summary.language}>{scheme.summary.text}</p>
                <a className="hero-source" href={scheme.summary.url} target="_blank" rel="noopener noreferrer">
                  {scheme.summary.source_title}, {t("page")} {scheme.summary.pages}
                </a>
              </>
            ) : (
              <p>
                {scheme.department || scheme.jurisdiction}
                {scheme.department && <span className="hero-sub">{scheme.jurisdiction}</span>}
              </p>
            )}
          </div>
        )}
      </header>

      <div className="detail-sheet">
        <button type="button" className="qualify-banner" onClick={startCheck}>
          <span className="qualify-icon"><IconCheckBadge size={24} /></span>
          <span>{t("mayQualifyBanner")}</span>
        </button>

        {SECTIONS.map(({ kind, label }) => (
          <div key={kind} ref={kind === "eligibility" ? eligRef : undefined}>
            <Accordion title={t(label)} open={open.has(kind)} onToggle={() => toggleSection(kind)}>
              <ChecklistOrSection schemeId={schemeId} kind={kind} />
              {kind === "eligibility" && (
                checking ? (
                  <div className="wizard-wrap"><EligibilityWizard schemeId={schemeId} /></div>
                ) : (
                  <button type="button" className="primary block" onClick={() => setChecking(true)}>{t("checkMine")}</button>
                )
              )}
            </Accordion>
          </div>
        ))}

        <AlertToggle schemeId={schemeId} />

        {scheme?.official_url && (
          <a className="portal-link" href={scheme.official_url} target="_blank" rel="noopener noreferrer">
            {t("officialPortal")} <IconExternal size={16} />
          </a>
        )}
      </div>
      {toast && <p className="toast" role="status">{toast}</p>}
    </div>
  );
}

function AlertToggle({ schemeId }: { schemeId: string }) {
  const lang = useLang();
  const t = useT();
  const { state, failed, unsupported, toggle } = useSchemeAlert(schemeId, lang);
  if (state === "unavailable") return null;
  const on = state === "on";
  return (
    <section className={on ? "alert-toggle on" : "alert-toggle"} aria-live="polite">
      <span className="alert-icon"><IconBell size={20} filled={on} /></span>
      <div className="alert-text">
        <strong>{on ? t("alertOn") : t("alertFollow")}</strong>
        <small>{state === "blocked" ? t("alertBlocked") : unsupported ? t("alertUnsupported") : failed ? t("alertFailed") : t("alertPrivacy")}</small>
      </div>
      <button type="button" className={on ? "chip" : "primary"} aria-pressed={on} disabled={state === "busy" || state === "blocked"}
        onClick={toggle}>
        {on ? t("alertStop") : t("alertStart")}
      </button>
    </section>
  );
}
