import { useState } from "react";
import { ArchiveFeed } from "./components/ArchiveFeed";
import { StudioWorkspace } from "./components/StudioWorkspace";
import type { StudioSession, TabId, VerticalId } from "./types/studio";

export const NAV_TABS: readonly { id: TabId; label: string; emoji: string }[] = [
  { id: "robin_4cut", label: "로빈네컷", emoji: "🎨" },
  { id: "card_news", label: "카드뉴스", emoji: "🖼️" },
  { id: "cinematic", label: "시네마틱", emoji: "🎬" },
  { id: "archive", label: "보관함", emoji: "📦" },
] as const;

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>("robin_4cut");
  const [sessionsByVertical, setSessionsByVertical] = useState<
    Record<VerticalId, StudioSession | null>
  >({
    robin_4cut: null,
    card_news: null,
    cinematic: null,
  });

  function updateVerticalSession(vertical: VerticalId, session: StudioSession | null) {
    setSessionsByVertical((prev) => ({ ...prev, [vertical]: session }));
  }

  function handleOpenFromArchive(session: StudioSession) {
    updateVerticalSession(session.vertical, session);
    setActiveTab(session.vertical);
  }

  return (
    <div className="app">
      <main className="content">
        {activeTab === "archive" ? (
          <ArchiveFeed onOpenSession={handleOpenFromArchive} />
        ) : (
          <StudioWorkspace
            vertical={activeTab}
            session={sessionsByVertical[activeTab]}
            onSessionChange={(next) => updateVerticalSession(activeTab, next)}
          />
        )}
      </main>

      <nav className="bottom-nav" aria-label="메인 메뉴">
        {NAV_TABS.map((t) => {
          const isActive = t.id === activeTab;
          return (
            <button
              key={t.id}
              type="button"
              className={isActive ? "active" : ""}
              aria-current={isActive ? "page" : undefined}
              onClick={() => setActiveTab(t.id)}
            >
              <span className="nav-emoji" aria-hidden="true">
                {t.emoji}
              </span>
              <span className="nav-label">{t.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
