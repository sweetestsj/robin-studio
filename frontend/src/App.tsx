import { useState } from "react";
import { ArchiveFeed } from "./components/ArchiveFeed";
import { StudioWorkspace } from "./components/StudioWorkspace";
import { Lang, loadSavedLang, saveLang, UI_STRINGS } from "./i18n";
import type { StudioSession, TabId, VerticalId } from "./types/studio";

export const NAV_TABS: readonly { id: TabId; emoji: string }[] = [
  { id: "robin_4cut", emoji: "🎨" },
  { id: "card_news", emoji: "🖼️" },
  { id: "cinematic", emoji: "🎬" },
  { id: "archive", emoji: "📦" },
] as const;

export default function App() {
  const [lang, setLang] = useState<Lang>(() => loadSavedLang());
  const [activeTab, setActiveTab] = useState<TabId>("robin_4cut");
  const [sessionsByVertical, setSessionsByVertical] = useState<
    Record<VerticalId, StudioSession | null>
  >({
    robin_4cut: null,
    card_news: null,
    cinematic: null,
  });

  const t = UI_STRINGS[lang];

  function handleChangeLang(next: Lang) {
    setLang(next);
    saveLang(next);
  }

  function updateVerticalSession(vertical: VerticalId, session: StudioSession | null) {
    setSessionsByVertical((prev) => ({ ...prev, [vertical]: session }));
  }

  function handleOpenFromArchive(session: StudioSession) {
    updateVerticalSession(session.vertical, session);
    setActiveTab(session.vertical);
  }

  return (
    <div className="app">
      <header className="top-bar">
        <span className="brand-title">🐣 {t.brand}</span>
        <div className="lang-toggle" role="group" aria-label="Language">
          <button
            type="button"
            className={`lang-btn ${lang === "ko" ? "active" : ""}`}
            aria-pressed={lang === "ko"}
            onClick={() => handleChangeLang("ko")}
          >
            한국어
          </button>
          <button
            type="button"
            className={`lang-btn ${lang === "en" ? "active" : ""}`}
            aria-pressed={lang === "en"}
            onClick={() => handleChangeLang("en")}
          >
            EN
          </button>
        </div>
      </header>

      <main className="content">
        {activeTab === "archive" ? (
          <ArchiveFeed lang={lang} onOpenSession={handleOpenFromArchive} />
        ) : (
          <StudioWorkspace
            vertical={activeTab}
            lang={lang}
            session={sessionsByVertical[activeTab]}
            onSessionChange={(next) => updateVerticalSession(activeTab, next)}
          />
        )}
      </main>

      <nav className="bottom-nav" aria-label={t.mainNavAria}>
        {NAV_TABS.map((tab) => {
          const isActive = tab.id === activeTab;
          return (
            <button
              key={tab.id}
              type="button"
              className={isActive ? "active" : ""}
              aria-current={isActive ? "page" : undefined}
              onClick={() => setActiveTab(tab.id)}
            >
              <span className="nav-emoji" aria-hidden="true">
                {tab.emoji}
              </span>
              <span className="nav-label">{t.tabs[tab.id]}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
