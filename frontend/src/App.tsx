import { useEffect, useState } from "react";
import { AdminApp } from "./admin/AdminApp";
import { api, type Lang, type Scheme } from "./api";
import { Chat } from "./components/Chat";
import { IconBookmark, IconChat, IconHome } from "./components/Icons";
import { LangContext, t } from "./i18n";
import { href, useHashRoute } from "./lib";
import { Home } from "./screens/Home";
import { CompareScreen } from "./screens/Compare";
import { CheckScreen, SavedScreen, TitleBar } from "./screens/Lists";
import { SchemeDetail } from "./screens/SchemeDetail";

const JURISDICTION = "Maharashtra"; // Maharashtra-first pilot
const LANG_KEY = "jansahayak.lang";

function initialLang(): Lang {
  const stored = localStorage.getItem(LANG_KEY);
  return stored === "hi" || stored === "mr" || stored === "en" ? stored : "en";
}

export default function App() {
  const [lang, setLang] = useState<Lang>(initialLang);
  const [schemes, setSchemes] = useState<Scheme[] | null>(null);
  const route = useHashRoute();
  const [page, id, sub] = route;

  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem(LANG_KEY, lang);
  }, [lang]);

  useEffect(() => {
    api.schemes(JURISDICTION, lang).then(setSchemes).catch(() => setSchemes([]));
  }, [lang]);

  // Reviewer tool: reached only by URL (#/admin), never linked from the citizen screens.
  // Every admin action is still authorised server-side.
  if (page === "admin") return <AdminApp />;

  let screen;
  if (page === "scheme" && id) screen = <SchemeDetail key={id} schemeId={id} startWithCheck={sub === "check"} />;
  else if (page === "saved") screen = <SavedScreen schemes={schemes} />;
  else if (page === "compare" && id) screen = <CompareScreen ids={id.split(",").slice(0, 3)} />;
  else if (page === "check") screen = <CheckScreen schemes={schemes} />;
  else if (page === "ask")
    screen = (
      <div className="screen">
        <TitleBar title={t("askTitle", lang)} />
        <Chat jurisdiction={JURISDICTION} />
      </div>
    );
  else screen = <Home schemes={schemes} jurisdiction={JURISDICTION} lang={lang} setLang={setLang} />;

  const tab = page === "ask" ? "ask" : page === "saved" || page === "compare" ? "saved" : page === "scheme" ? "" : "home";

  return (
    <LangContext.Provider value={lang}>
      <div className="phone">
        <main>{screen}</main>
        <p className="privacy">{t("privacy", lang)}</p>
        {page !== "ask" && (
          <nav className="tabbar" aria-label="Main">
            <a href={href()} aria-current={tab === "home" ? "page" : undefined}><IconHome /> {t("tabHome", lang)}</a>
            <a href={href("ask")}><IconChat /> {t("tabAsk", lang)}</a>
            <a href={href("saved")} aria-current={tab === "saved" ? "page" : undefined}><IconBookmark /> {t("savedSchemes", lang)}</a>
          </nav>
        )}
      </div>
    </LangContext.Provider>
  );
}
