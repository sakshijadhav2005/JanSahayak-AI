import type { Scheme } from "../api";
import { useT } from "../i18n";
import { href } from "../lib";
import { IconArrow, IconBookmark } from "./Icons";

export function SchemeCard({
  scheme, saved, onToggleSave, check = false, updated = false,
}: { scheme: Scheme; saved: boolean; onToggleSave: () => void; check?: boolean; updated?: boolean }) {
  const t = useT();
  const target = check ? href("scheme", scheme.id, "check") : href("scheme", scheme.id);
  return (
    <li className="scheme-card">
      <div className="scheme-card-head">
        <a className="scheme-card-name" href={target}>
          {scheme.name}
          {updated && <span className="updated-pill" title={t("updatedHint")}>{t("updated")}</span>}
        </a>
        <button
          type="button"
          className={saved ? "icon-btn bookmark on" : "icon-btn bookmark"}
          aria-pressed={saved}
          aria-label={saved ? t("unsave") : t("save")}
          onClick={onToggleSave}
        >
          <IconBookmark size={18} filled={saved} />
        </button>
      </div>
      <div className="scheme-card-foot">
        {scheme.summary ? (
          <p className="scheme-card-summary" lang={scheme.summary.language}>{scheme.summary.text}</p>
        ) : (
          <p className="scheme-card-dept">{scheme.department || scheme.jurisdiction}</p>
        )}
        <a className="round-arrow" href={target} aria-label={`${t("openScheme")}: ${scheme.name}`} tabIndex={-1}>
          <IconArrow size={18} />
        </a>
      </div>
    </li>
  );
}
