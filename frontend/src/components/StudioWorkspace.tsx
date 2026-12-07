import { FormEvent, useEffect, useMemo, useState } from "react";
import { createSession, resetSession, submitFeedback } from "../api/studio";
import {
  FEEDBACK_KIND_LABELS,
  ROBIN_4CUT_STYLES,
  RobinStyleId,
  SessionVersion,
  StudioSession,
  VERTICALS,
  VerticalId,
} from "../types/studio";
import { saveOrShareAsset } from "../utils/share";

interface StudioWorkspaceProps {
  vertical: VerticalId;
  session: StudioSession | null;
  onSessionChange: (session: StudioSession | null) => void;
}

export function StudioWorkspace({
  vertical,
  session,
  onSessionChange,
}: StudioWorkspaceProps) {
  const meta = VERTICALS[vertical];
  const [prompt, setPrompt] = useState("");
  const [selectedStyle, setSelectedStyle] = useState<RobinStyleId>("pastel");
  const [feedback, setFeedback] = useState("");
  const [selectedVersionNum, setSelectedVersionNum] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedVersionNum(session?.current_version ?? null);
    setError(null);
    setNotice(null);
  }, [session?.id, session?.current_version]);

  const activeVersion: SessionVersion | null = useMemo(() => {
    if (!session || session.versions.length === 0) return null;
    if (selectedVersionNum !== null) {
      const match = session.versions.find((v) => v.version === selectedVersionNum);
      if (match) return match;
    }
    return session.versions[session.versions.length - 1] ?? null;
  }, [session, selectedVersionNum]);

  async function handleGenerateDraft(e: FormEvent) {
    e.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const options = vertical === "robin_4cut" ? { style: selectedStyle } : undefined;
      const created = await createSession(vertical, trimmed, options);
      onSessionChange(created);
      setPrompt("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "초안 생성 중 오류가 발생했어요.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSendFeedback(e: FormEvent) {
    e.preventDefault();
    if (!session || busy) return;
    const trimmed = feedback.trim();
    if (!trimmed) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await submitFeedback(session.id, trimmed);
      onSessionChange(updated);
      setFeedback("");
      if (updated.current_version === 0) {
        onSessionChange(null);
        setNotice("초기화했어요. 새로운 아이디어를 입력해 보세요!");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "수정 요청 중 오류가 발생했어요.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReset() {
    if (!session || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await resetSession(session.id);
      onSessionChange(null);
      setFeedback("");
      setPrompt("");
      setNotice("초기화했어요. 처음부터 새로 만들 수 있어요.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "초기화 중 오류가 발생했어요.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveOrShare() {
    if (!session || !activeVersion?.output_url || sharing) return;
    setSharing(true);
    setError(null);
    setNotice(null);
    try {
      const ext = activeVersion.media_type === "video/mp4" ? "mp4" : "png";
      const outcome = await saveOrShareAsset({
        url: activeVersion.output_url,
        filename: `robin-${vertical}-v${activeVersion.version}.${ext}`,
        title: `${meta.label} v${activeVersion.version}`,
        mimeType: activeVersion.media_type,
      });
      if (outcome === "shared") {
        setNotice("공유 시트를 열었어요.");
      } else if (outcome === "downloaded") {
        setNotice("기기에 저장을 시작했어요.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장/공유 중 오류가 발생했어요.");
    } finally {
      setSharing(false);
    }
  }

  return (
    <section className="workspace" aria-label={meta.label}>
      <header className="workspace-header">
        <div className="workspace-title-row">
          <span className="workspace-emoji" aria-hidden="true">
            {meta.emoji}
          </span>
          <div>
            <h1>{meta.label}</h1>
            <p className="subtitle">{meta.description}</p>
          </div>
        </div>
      </header>

      {error && (
        <div className="banner banner-error" role="alert">
          {error}
        </div>
      )}
      {notice && (
        <div className="banner banner-info" role="status">
          {notice}
        </div>
      )}

      {!session ? (
        <form className="card prompt-card" onSubmit={handleGenerateDraft}>
          {vertical === "robin_4cut" && (
            <div className="style-picker">
              <span className="field-label">그림 스타일</span>
              <div className="chip-row" role="radiogroup" aria-label="그림 스타일 선택">
                {ROBIN_4CUT_STYLES.map((st) => (
                  <button
                    key={st.id}
                    type="button"
                    role="radio"
                    aria-checked={selectedStyle === st.id}
                    className={`chip ${selectedStyle === st.id ? "chip-active" : ""}`}
                    disabled={busy}
                    onClick={() => setSelectedStyle(st.id)}
                  >
                    {st.emoji} {st.label}
                  </button>
                ))}
              </div>
            </div>
          )}
          <label className="field-label" htmlFor={`prompt-${vertical}`}>
            어떤 추억을 만들어 볼까요?
          </label>
          <textarea
            id={`prompt-${vertical}`}
            className="textarea"
            rows={4}
            placeholder={meta.placeholder}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            disabled={busy}
          />
          <div className="chip-row" aria-label="예시 프롬프트">
            {meta.examplePrompts.map((ex) => (
              <button
                key={ex}
                type="button"
                className="chip"
                disabled={busy}
                onClick={() => setPrompt(ex)}
              >
                {ex}
              </button>
            ))}
          </div>
          <button
            type="submit"
            className="btn btn-primary btn-full"
            disabled={busy || !prompt.trim()}
          >
            {busy ? "초안 만드는 중..." : "초안 만들기"}
          </button>
        </form>
      ) : (
        <div className="iteration-stack">
          <div className="card preview-card">
            <div className="preview-meta">
              <span className="prompt-pill">{session.prompt}</span>
              {activeVersion?.feedback_kind && (
                <span className="kind-badge">
                  {FEEDBACK_KIND_LABELS[activeVersion.feedback_kind]}
                </span>
              )}
            </div>

            <div className="media-frame">
              {activeVersion?.output_url ? (
                activeVersion.media_type === "video/mp4" ? (
                  <video
                    key={activeVersion.output_url}
                    src={activeVersion.output_url}
                    controls
                    playsInline
                    className="media-content"
                  />
                ) : (
                  <img
                    src={activeVersion.output_url}
                    alt={`${meta.label} 버전 ${activeVersion.version}`}
                    className="media-content"
                  />
                )
              ) : (
                <div className="media-placeholder">
                  <span className="placeholder-emoji" aria-hidden="true">
                    {meta.emoji}
                  </span>
                  <p>
                    <strong>v{activeVersion?.version ?? session.current_version}</strong> 초안이
                    준비되었어요
                  </p>
                  {activeVersion?.feedback && (
                    <p className="placeholder-sub">반영된 요청: “{activeVersion.feedback}”</p>
                  )}
                </div>
              )}
            </div>

            {session.versions.length > 0 && (
              <div className="version-bar" aria-label="버전 히스토리">
                {session.versions.map((v) => {
                  const isCurrent = activeVersion?.version === v.version;
                  return (
                    <button
                      key={v.version}
                      type="button"
                      className={`version-pill ${isCurrent ? "active" : ""}`}
                      aria-pressed={isCurrent}
                      onClick={() => setSelectedVersionNum(v.version)}
                    >
                      v{v.version}
                    </button>
                  );
                })}
              </div>
            )}

            <div className="action-row">
              <button
                type="button"
                className="btn btn-primary"
                disabled={sharing || !activeVersion?.output_url}
                onClick={handleSaveOrShare}
              >
                {sharing ? "준비 중..." : "저장 / 공유"}
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={busy}
                onClick={handleReset}
              >
                초기화
              </button>
            </div>
          </div>

          <form className="card feedback-card" onSubmit={handleSendFeedback}>
            <label className="field-label" htmlFor={`feedback-${vertical}`}>
              수정하고 싶은 부분을 알려주세요
            </label>
            <div className="chip-row" aria-label="빠른 수정 제안">
              {meta.quickFeedback.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="chip"
                  disabled={busy}
                  onClick={() => setFeedback(q)}
                >
                  {q}
                </button>
              ))}
            </div>
            <div className="feedback-input-row">
              <input
                id={`feedback-${vertical}`}
                type="text"
                className="text-input"
                placeholder="예: 2번 컷 문구를 '신나는 하루!'로 바꿔줘"
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                disabled={busy}
              />
              <button
                type="submit"
                className="btn btn-secondary"
                disabled={busy || !feedback.trim()}
              >
                {busy ? "반영 중" : "보내기"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
