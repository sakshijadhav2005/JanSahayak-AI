import { Fragment, useEffect, useState } from "react";
import { api, type Checklist, type CompareItem } from "../api";
import { IconExternal } from "../components/Icons";
import { conditionText, useLang, useT } from "../i18n";
import { href } from "../lib";
import { TitleBar } from "./Lists";

function ListCell({ list }: { list: Checklist | null }) {
  const t = useT();
  if (!list) return <span className="muted">{t("notReviewed")}</span>;
  const Items = list.kind === "steps" ? "ol" : "ul";
  return <Items className="compare-list" lang={list.language}>{list.items.map((i, n) => <li key={n}>{i.text}</li>)}</Items>;
}

/** Side by side, from reviewed data only. Each scheme is a column; rows are the same questions. */
export function CompareScreen({ ids }: { ids: string[] }) {
  const t = useT();
  const lang = useLang();
  const [items, setItems] = useState<CompareItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    api.compare(ids, lang).then(setItems).catch(() => setFailed(true));
  }, [ids.join(","), lang]);

  const rows: { label: string; cell: (s: CompareItem) => JSX.Element }[] = [
    {
      label: t("about"),
      cell: (s) => s.summary ? <p lang={s.summary.language}>{s.summary.text}</p> : <span className="muted">{t("notReviewed")}</span>,
    },
    {
      label: t("eligibility"),
      cell: (s) => s.conditions.length ? (
        <ul className="compare-list">{s.conditions.map((c, i) => <li key={i}>{conditionText(c, lang)}</li>)}</ul>
      ) : <span className="muted">{t("notReviewed")}</span>,
    },
    { label: t("documents"), cell: (s) => <ListCell list={s.documents} /> },
    { label: t("application"), cell: (s) => <ListCell list={s.steps} /> },
    {
      label: t("officialPortal"),
      cell: (s) => s.official_url
        ? <a href={s.official_url} target="_blank" rel="noopener noreferrer" className="compare-link">{new URL(s.official_url).hostname} <IconExternal size={14} /></a>
        : <span className="muted">—</span>,
    },
  ];

  return (
    <div className="screen">
      <TitleBar title={t("compareTitle")} />
      {failed ? <p className="error">{t("error")}</p> : items === null ? <p className="muted">{t("loading")}</p> : (
        <>
          <div className="compare-scroll" role="region" aria-label={t("compareTitle")} tabIndex={0}>
            <table className="compare" style={{ ["--cols" as string]: items.length }}>
              <thead>
                <tr>
                  {items.map((s) => <th key={s.id} scope="col"><a href={href("scheme", s.id)}>{s.name}</a></th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <Fragment key={r.label}>
                    <tr className="compare-row-label"><th colSpan={items.length} scope="colgroup">{r.label}</th></tr>
                    <tr>{items.map((s) => <td key={s.id}>{r.cell(s)}</td>)}</tr>
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">{t("compareNote")}</p>
        </>
      )}
    </div>
  );
}
