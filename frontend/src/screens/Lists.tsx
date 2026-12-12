import { useMemo, useState } from "react";
import type { Scheme } from "../api";
import { IconBack } from "../components/Icons";
import { SchemeCard } from "../components/SchemeCard";
import { useT } from "../i18n";
import { goBack, href, useSaved, wasUpdated } from "../lib";
import { filterSchemes, SearchBox } from "./Home";

export function TitleBar({ title }: { title: string }) {
  const t = useT();
  return (
    <div className="title-bar">
      <button type="button" className="icon-btn" aria-label={t("back")} onClick={goBack}><IconBack size={22} /></button>
      <h1>{title}</h1>
    </div>
  );
}

export function SavedScreen({ schemes }: { schemes: Scheme[] | null }) {
  const t = useT();
  const { saved, isSaved, toggle } = useSaved();
  const [q, setQ] = useState("");
  // Keep the saved order (most recent first); ignore ids for schemes that no longer exist.
  const mine = useMemo(() => {
    const byId = new Map((schemes ?? []).map((s) => [s.id, s]));
    return saved.map((id) => byId.get(id)).filter((s): s is Scheme => Boolean(s));
  }, [schemes, saved]);
  const shown = filterSchemes(mine, q);
  const [picking, setPicking] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const flip = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : p.length < 3 ? [...p, id] : p));

  if (picking) {
    return (
      <div className="screen">
        <TitleBar title={t("compareTitle")} />
        <p className="lead">{t("comparePick")}</p>
        <ul className="pick-list">
          {mine.map((s) => (
            <li key={s.id}>
              <label className={picked.includes(s.id) ? "pick on" : "pick"}>
                <input type="checkbox" checked={picked.includes(s.id)} onChange={() => flip(s.id)}
                  disabled={!picked.includes(s.id) && picked.length >= 3} />
                <span>{s.name}</span>
              </label>
            </li>
          ))}
        </ul>
        <div className="pick-actions">
          <a className={picked.length >= 2 ? "primary-link" : "primary-link disabled"} aria-disabled={picked.length < 2}
            href={picked.length >= 2 ? href("compare", picked.join(",")) : undefined}>
            {t("compareCount").replace("{n}", String(picked.length))}
          </a>
          <button type="button" className="chip" onClick={() => { setPicking(false); setPicked([]); }}>{t("cancel")}</button>
        </div>
      </div>
    );
  }

  return (
    <div className="screen">
      <TitleBar title={t("savedSchemes")} />
      <SearchBox value={q} onChange={setQ} />
      {mine.length >= 2 && (
        <button type="button" className="chip compare-chip" onClick={() => setPicking(true)}>{t("compare")}</button>
      )}
      {schemes === null ? (
        <p className="muted">{t("loading")}</p>
      ) : mine.length === 0 ? (
        <p className="empty">{t("noSaved")}</p>
      ) : shown.length === 0 ? (
        <p className="empty">{t("noMatch")}</p>
      ) : (
        <ul className="scheme-list">
          {shown.map((s) => (
            <SchemeCard key={s.id} scheme={s} saved={isSaved(s.id)} onToggleSave={() => toggle(s.id)}
              updated={wasUpdated(s.id, s.updated_at)} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function CheckScreen({ schemes }: { schemes: Scheme[] | null }) {
  const t = useT();
  const { isSaved, toggle } = useSaved();
  const [q, setQ] = useState("");
  const shown = filterSchemes(schemes ?? [], q);
  return (
    <div className="screen">
      <TitleBar title={t("checkEligibility")} />
      <p className="lead">{t("pickToCheck")}</p>
      <SearchBox value={q} onChange={setQ} />
      {schemes === null ? (
        <p className="muted">{t("loading")}</p>
      ) : shown.length === 0 ? (
        <p className="empty">{schemes.length ? t("noMatch") : t("noSchemes")}</p>
      ) : (
        <ul className="scheme-list">
          {shown.map((s) => (
            <SchemeCard key={s.id} scheme={s} check saved={isSaved(s.id)} onToggleSave={() => toggle(s.id)} />
          ))}
        </ul>
      )}
    </div>
  );
}
