import { useCallback, useEffect, useState } from "react";
import { getSession, listSessions } from "../api/studio";
import { StudioSession, VERTICALS, VerticalId } from "../types/studio";

interface ArchiveFeedProps {
  onOpenSession: (session: StudioSession) => void;
}

type FilterId = "all" | VerticalId;

const FILTERS: { id: FilterId; label: string }[] = [
  { id: "all", label: "전체" },
  { id: "robin_4cut", label: "로빈네컷" },
  { id: "card_news", label: "카드뉴스" },
  { id: "cinematic", label: "시네마틱" },
];

export function ArchiveFeed({ onOpenSession }: ArchiveFeedProps) {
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
      setError(err instanceof Error ? err.message : "보관함을 불러오지 못했어요.");
    } finally {
      setLoading(false);
    }
  }, [filter]);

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
    <section className="workspace" aria-label="보관함">
      <header className="workspace-header archive-header">
        <div>
          <h1>보관함</h1>
          <p className="subtitle">우리 가족이 함께 만든 추억들을 모아봐요</p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => void loadFeed()}
          disabled={loading}
        >
          새로고침
        </button>
      </header>

      <div className="chip-row" role="tablist" aria-label="보관함 필터">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            role="tab"
            aria-selected={filter === f.id}
            className={`chip ${filter === f.id ? "chip-active" : ""}`}
            onClick={() => setFilter(f.id)}
          >
            {f.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="card empty-card">보관함을 불러오는 중이에요...</div>
      ) : items.length === 0 ? (
        <div className="card empty-card">
          <p>아직 저장된 작품이 없어요 🐣</p>
          <p className="subtitle">로빈네컷, 카드뉴스, 시네마틱 탭에서 첫 추억을 만들어 보세요!</p>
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
                  <span className="archive-badge">{meta.label}</span>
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
