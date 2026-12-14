import { useCallback, useEffect, useState } from "react";
import { getSession, listSessions } from "../api/studio";
import { Lang, UI_STRINGS } from "../i18n";
import { StudioSession, VERTICALS, VerticalId } from "../types/studio";

interface ArchiveFeedProps {
  lang: Lang;
  onOpenSession: (session: StudioSession) => void;
}

type FilterId = "all" | VerticalId;

const FILTER_IDS: readonly FilterId[] = ["all", "robin_4cut", "photo_4cut", "card_news", "cinematic"];

export function ArchiveFeed({ lang, onOpenSession }: ArchiveFeedProps) {
  const t = UI_STRINGS[lang];
  const [filter, setFilter] = useState<FilterId>("all");
  const [items, setItems] = useState<StudioSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFeed = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listSessions(filter === "all" ? undefined : filter);
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.archiveLoadErr);
    } finally {
      setLoading(false);
    }
  }, [filter, t.archiveLoadErr]);

  useEffect(() => {
    void loadFeed();
  }, [loadFeed]);

  async function handleSelectItem(item: StudioSession) {
    try {
      const detail = await getSession(item.id);
      onOpenSession(detail);
    } catch {
      onOpenSession(item);
    }
  }

  return (
    <section className="workspace" aria-label={t.archiveTitle}>
      <header className="workspace-header archive-header">
        <div>
          <h1>{t.archiveTitle}</h1>
          <p className="subtitle">{t.archiveSubtitle}</p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => void loadFeed()}
          disabled={loading}
        >
          {t.archiveRefresh}
        </button>
      </header>

      <div className="chip-row" role="tablist" aria-label={t.archiveFilterAria}>
        {FILTER_IDS.map((fid) => (
          <button
            key={fid}
            type="button"
            role="tab"
            aria-selected={filter === fid}
            className={`chip ${filter === fid ? "chip-active" : ""}`}
            onClick={() => setFilter(fid)}
          >
            {fid === "all" ? t.archiveFilterAll : t.tabs[fid]}
          </button>
        ))}
      </div>

      {error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="card empty-card">{t.archiveLoading}</div>
      ) : items.length === 0 ? (
        <div className="card empty-card">
          <p>{t.archiveEmptyTitle}</p>
          <p className="subtitle">{t.archiveEmptySub}</p>
        </div>
      ) : (
        <div className="archive-grid">
          {items.map((item) => {
            const meta = VERTICALS[item.vertical];
            return (
              <button
                key={item.id}
                type="button"
                className="archive-card"
                onClick={() => void handleSelectItem(item)}
              >
                <div className="archive-thumb">
                  {item.latest_output_url ? (
                    item.latest_media_type === "video/mp4" ? (
                      <video
                        src={item.latest_output_url}
                        muted
                        playsInline
                        className="archive-media"
                      />
                    ) : (
                      <img
                        src={item.latest_output_url}
                        alt={item.prompt}
                        className="archive-media"
                      />
                    )
                  ) : (
                    <span className="archive-thumb-emoji" aria-hidden="true">
                      {meta.emoji}
                    </span>
                  )}
                  <span className="archive-badge">{t.tabs[item.vertical]}</span>
                </div>
                <div className="archive-info">
                  <p className="archive-prompt">{item.prompt}</p>
                  <span className="archive-meta">v{item.current_version}</span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
