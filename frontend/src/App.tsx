import { FormEvent, useEffect, useState } from "react";
import { getAuthStatus, loginWithPasscode, logoutPasscode } from "./api/studio";
import { ArchiveFeed } from "./components/ArchiveFeed";
import { StudioWorkspace } from "./components/StudioWorkspace";
import { Lang, loadSavedLang, saveLang, UI_STRINGS } from "./i18n";
import type { StudioSession, TabId, VerticalId } from "./types/studio";

export const NAV_TABS: readonly { id: TabId; emoji: string }[] = [
  { id: "robin_4cut", emoji: "🎨" },
  { id: "photo_4cut", emoji: "📸" },
  { id: "card_news", emoji: "🖼️" },
  { id: "cinematic", emoji: "🎬" },
  { id: "archive", emoji: "📦" },
] as const;

export default function App() {
  const [lang, setLang] = useState<Lang>(() => loadSavedLang());
  const [activeTab, setActiveTab] = useState<TabId>("robin_4cut");
  const [authChecked, setAuthChecked] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [passcode, setPasscode] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [sessionsByVertical, setSessionsByVertical] = useState<
    Record<VerticalId, StudioSession | null>
  >({
    robin_4cut: null,
    photo_4cut: null,
    card_news: null,
    cinematic: null,
  });

  const t = UI_STRINGS[lang];

  useEffect(() => {
    let active = true;
    getAuthStatus()
      .then((res) => {
        if (!active) return;
        setAuthRequired(res.required);
        setAuthenticated(res.authenticated);
      })
      .catch(() => {
        if (!active) return;
        setAuthRequired(false);
        setAuthenticated(true);
      })
      .finally(() => {
        if (active) setAuthChecked(true);
      });
    return () => {
      active = false;
    };
  }, []);

  function handleChangeLang(next: Lang) {
    setLang(next);
    saveLang(next);
  }

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    const trimmed = passcode.trim();
    if (!trimmed || authBusy) return;
    setAuthBusy(true);
    setAuthError(null);
    try {
      const res = await loginWithPasscode(trimmed);
      setAuthRequired(res.required);
      setAuthenticated(res.authenticated);
      setPasscode("");
    } catch {
      setAuthError(t.gateError);
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleLock() {
    try {
      const res = await logoutPasscode();
      setAuthRequired(res.required);
      setAuthenticated(res.authenticated);
    } catch {
      setAuthenticated(false);
    }
  }

  function updateVerticalSession(vertical: VerticalId, session: StudioSession | null) {
    setSessionsByVertical((prev) => ({ ...prev, [vertical]: session }));
  }

  function handleOpenFromArchive(session: StudioSession) {
    updateVerticalSession(session.vertical, session);
    setActiveTab(session.vertical);
  }

  const showGate = authChecked && authRequired && !authenticated;

  return (
    <div className="app">
      <header className="top-bar">
        <span className="brand-title">🐣 {t.brand}</span>
        <div className="top-bar-actions">
          {authRequired && authenticated && (
            <button type="button" className="lock-btn" onClick={() => void handleLock()}>
              🔒 {t.logoutBtn}
            </button>
          )}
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
        </div>
      </header>

      {!authChecked ? (
        <main className="content" />
      ) : showGate ? (
        <main className="content gate-wrap">
          <form className="card passcode-card" onSubmit={handleLogin}>
            <h1>{t.gateTitle}</h1>
            <p className="subtitle">{t.gateSubtitle}</p>
            {authError && (
              <div className="banner banner-error" role="alert">
                {authError}
              </div>
            )}
            <input
              type="password"
              className="input"
              autoComplete="current-password"
              placeholder={t.gatePlaceholder}
              value={passcode}
              onChange={(e) => setPasscode(e.target.value)}
              disabled={authBusy}
            />
            <button
              type="submit"
              className="btn btn-primary btn-full"
              disabled={authBusy || !passcode.trim()}
            >
              {authBusy ? t.gateSubmitting : t.gateSubmit}
            </button>
          </form>
        </main>
      ) : (
        <>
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
        </>
      )}
    </div>
  );
}
