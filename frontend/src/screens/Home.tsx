import { useMemo, useState } from "react";
import type { Lang, Scheme } from "../api";
import { IconChat, IconCheckBadge, IconBookmark, IconPin, IconSearch } from "../components/Icons";
import { SchemeCard } from "../components/SchemeCard";
import { useT } from "../i18n";
import { href, useSaved } from "../lib";

export const LANGS: { code: Lang; label: string }[] = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "mr", label: "मराठी" },
];

export function LanguagePicker({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  const t = useT();
  return (
    <label className="lang-pick">
      <span className="sr-only">{t("language")}</span>
      <select value={lang} onChange={(e) => setLang(e.target.value as Lang)}>
        {LANGS.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
      </select>
    </label>
  );
}

export function filterSchemes(schemes: Scheme[], q: string) {
  const needle = q.trim().toLocaleLowerCase();
  if (!needle) return schemes;
  return schemes.filter((s) => `${s.name} ${s.department}`.toLocaleLowerCase().includes(needle));
}

export function SearchBox({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const t = useT();
  return (
    <label className="search">
      <span className="sr-only">{t("searchSchemes")}</span>
      <input type="search" value={value} placeholder={t("searchSchemes")} onChange={(e) => onChange(e.target.value)} />
      <IconSearch size={20} />
    </label>
  );
}

export function Home({
  schemes, jurisdiction, lang, setLang,
}: { schemes: Scheme[] | null; jurisdiction: string; lang: Lang; setLang: (l: Lang) => void }) {
  const t = useT();
  const { isSaved, toggle } = useSaved();
  const [q, setQ] = useState("");
  const shown = useMemo(() => filterSchemes(schemes ?? [], q), [schemes, q]);

  return (
    <div className="screen home">
      <div className="home-top">
        <p className="place"><IconPin size={15} /> {jurisdiction}</p>
        <LanguagePicker lang={lang} setLang={setLang} />
      </div>
      <h1 className="greeting">{t("namaste")}</h1>
      <p className="lead">{t("homeLead")}</p>

      <SearchBox value={q} onChange={setQ} />

      <div className="tiles">
        <a className="tile" href={href("check")}>
          <span className="tile-art tile-check"><IconCheckBadge size={30} /></span>
          <span className="tile-label">{t("checkEligibility")}</span>
        </a>
        <a className="tile" href={href("saved")}>
          <span className="tile-art tile-saved"><IconBookmark size={28} filled /></span>
          <span className="tile-label">{t("savedSchemes")}</span>
        </a>
      </div>

      <a className="ask-card" href={href("ask")}>
        <span className="ask-card-icon"><IconChat size={26} /></span>
        <span>
          <span className="ask-card-title">{t("askTitle")}</span>
          <span className="ask-card-body">{t("askBody")}</span>
        </span>
      </a>

      <h2 className="list-title">{t("allSchemes")}</h2>
      {schemes === null ? (
        <p className="muted">{t("loading")}</p>
      ) : schemes.length === 0 ? (
        <p className="empty">{t("noSchemes")}</p>
      ) : shown.length === 0 ? (
        <p className="empty">{t("noMatch")}</p>
      ) : (
        <ul className="scheme-list">
          {shown.map((s) => (
            <SchemeCard key={s.id} scheme={s} saved={isSaved(s.id)} onToggleSave={() => toggle(s.id)} />
          ))}
        </ul>
      )}
    </div>
  );
}
