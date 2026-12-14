import { FormEvent, KeyboardEvent, useEffect, useMemo, useState } from "react";
import { createSession, resetSession, submitFeedback } from "../api/studio";
import { Lang, UI_STRINGS } from "../i18n";
import {
  PHOTO_4CUT_FRAMES,
  PhotoFrameId,
  ROBIN_4CUT_STYLES,
  RobinStyleId,
  SessionVersion,
  StudioSession,
  VERTICALS,
  VerticalId,
} from "../types/studio";
import { downloadAsset, shareAsset } from "../utils/share";
import { GenerationProgress } from "./GenerationProgress";

interface StudioWorkspaceProps {
  vertical: VerticalId;
  lang: Lang;
  session: StudioSession | null;
  onSessionChange: (session: StudioSession | null) => void;
}

function buildDownloadFilename(vertical: VerticalId, version: number, ext: string): string {
  const dateTag = new Date().toISOString().slice(0, 10).replace(/-/g, "");
  const slug =
    vertical === "robin_4cut"
      ? "toon"
      : vertical === "photo_4cut"
        ? "4cut"
        : vertical.replace("_", "-");
  return `robin-${slug}-v${version}-${dateTag}.${ext}`;
}

export function StudioWorkspace({
  vertical,
  lang,
  session,
  onSessionChange,
}: StudioWorkspaceProps) {
  const meta = VERTICALS[vertical];
  const t = UI_STRINGS[lang];
  const vCopy = t.verticals[vertical];

  const [prompt, setPrompt] = useState("");
  const [selectedStyle, setSelectedStyle] = useState<RobinStyleId>("pastel");
  const [selectedFrame, setSelectedFrame] = useState<PhotoFrameId>("cream");
  const [feedback, setFeedback] = useState("");
  const [selectedVersionNum, setSelectedVersionNum] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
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
      const options: Record<string, unknown> = { language: lang };
      if (vertical === "robin_4cut") {
        options.style = selectedStyle;
      } else if (vertical === "photo_4cut") {
        options.frame = selectedFrame;
      }
      const created = await createSession(vertical, trimmed, options);
      onSessionChange(created);
      setPrompt("");
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errGenerate);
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
        setNotice(t.noticeResetFeedback);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errFeedback);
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
      setNotice(t.noticeResetDone);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errReset);
    } finally {
      setBusy(false);
    }
  }

  async function handleSave() {
    if (!session || !activeVersion?.output_url || saving) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const ext = activeVersion.media_type === "video/mp4" ? "mp4" : "png";
      const filename = buildDownloadFilename(vertical, activeVersion.version, ext);
      await downloadAsset({ url: activeVersion.output_url, filename });
      setNotice(t.noticeSaved(filename));
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errSave);
    } finally {
      setSaving(false);
    }
  }

  async function handleShare() {
    if (!session || !activeVersion?.output_url || sharing) return;
    setSharing(true);
    setError(null);
    setNotice(null);
    try {
      const ext = activeVersion.media_type === "video/mp4" ? "mp4" : "png";
      const filename = buildDownloadFilename(vertical, activeVersion.version, ext);
      const outcome = await shareAsset({
        url: activeVersion.output_url,
        filename,
        title: `${vCopy.label} v${activeVersion.version}`,
        mimeType: activeVersion.media_type,
      });
      if (outcome === "shared") {
        setNotice(t.noticeShared);
      } else if (outcome === "copied") {
        setNotice(t.noticeCopied);
      } else if (outcome === "downloaded") {
        setNotice(t.noticeShareFallbackDownload(filename));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errShare);
    } finally {
      setSharing(false);
    }
  }

  function fillNextPrompt() {
    if (busy || vCopy.examplePrompts.length === 0) return;
    const trimmed = prompt.trim();
    const existingIdx = vCopy.examplePrompts.indexOf(trimmed);
    const nextIdx = existingIdx === -1 ? 0 : (existingIdx + 1) % vCopy.examplePrompts.length;
    setPrompt(vCopy.examplePrompts[nextIdx] ?? "");
  }

  function fillNextFeedback() {
    if (busy || vCopy.quickFeedback.length === 0) return;
    const trimmed = feedback.trim();
    const existingIdx = vCopy.quickFeedback.indexOf(trimmed);
    const nextIdx = existingIdx === -1 ? 0 : (existingIdx + 1) % vCopy.quickFeedback.length;
    setFeedback(vCopy.quickFeedback[nextIdx] ?? "");
  }

  function handlePromptKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key !== "Tab" || e.shiftKey || busy || vCopy.examplePrompts.length === 0) return;
    const trimmed = prompt.trim();
    if (!trimmed || vCopy.examplePrompts.includes(trimmed)) {
      e.preventDefault();
      fillNextPrompt();
    }
  }

  function handleFeedbackKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key !== "Tab" || e.shiftKey || busy || vCopy.quickFeedback.length === 0) return;
    const trimmed = feedback.trim();
    if (!trimmed || vCopy.quickFeedback.includes(trimmed)) {
      e.preventDefault();
      fillNextFeedback();
    }
  }

  async function handleQuickSlotSwap(slotNum: number) {
    if (!session || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await submitFeedback(session.id, `${slotNum}번 사진 바꿔줘`);
      onSessionChange(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.errFeedback);
    } finally {
      setBusy(false);
    }
  }

  const specWarning =
    typeof activeVersion?.spec?.warning === "string" ? activeVersion.spec.warning : null;

  return (
    <section className="workspace" aria-label={vCopy.label}>
      <header className="workspace-header">
        <div className="workspace-title-row">
          <span className="workspace-emoji" aria-hidden="true">
            {meta.emoji}
          </span>
          <div>
            <h1>{vCopy.label}</h1>
            <p className="subtitle">{vCopy.description}</p>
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
      {!error && !notice && specWarning && (
        <div className="banner banner-info" role="status">
          💡 {specWarning}
        </div>
      )}

      {!session ? (
        <form className="card prompt-card" onSubmit={handleGenerateDraft}>
          {vertical === "robin_4cut" && (
            <div className="style-picker">
              <span className="field-label">{t.styleLabel}</span>
              <div className="chip-row" role="radiogroup" aria-label={t.styleAria}>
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
                    {st.emoji} {t.styles[st.id]}
                  </button>
                ))}
              </div>
            </div>
          )}
          {vertical === "photo_4cut" && (
            <div className="style-picker">
              <span className="field-label">{t.frameLabel}</span>
              <div className="chip-row" role="radiogroup" aria-label={t.frameAria}>
                {PHOTO_4CUT_FRAMES.map((fr) => (
                  <button
                    key={fr.id}
                    type="button"
                    role="radio"
                    aria-checked={selectedFrame === fr.id}
                    className={`chip ${selectedFrame === fr.id ? "chip-active" : ""}`}
                    disabled={busy}
                    onClick={() => setSelectedFrame(fr.id)}
                  >
                    {fr.emoji} {t.frames[fr.id]}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="field-label-row">
            <label className="field-label" htmlFor={`prompt-${vertical}`}>
              {t.promptLabel}
            </label>
            <button
              type="button"
              className="autofill-btn"
              disabled={busy}
              onClick={fillNextPrompt}
            >
              ✨ {t.autoFillBtn}
            </button>
          </div>
          <textarea
            id={`prompt-${vertical}`}
            className="textarea"
            rows={4}
            placeholder={vCopy.placeholder}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={handlePromptKeyDown}
            disabled={busy}
          />
          <div className="chip-row" aria-label={t.examplePromptsAria}>
            {vCopy.examplePrompts.map((ex) => (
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
            {busy ? t.generateBusy : t.generateIdle}
          </button>
          {busy && <GenerationProgress vertical={vertical} lang={lang} mode="draft" />}
        </form>
      ) : (
        <div className="iteration-stack">
          <div className="card preview-card">
            <div className="preview-meta">
              <span className="prompt-pill">{session.prompt}</span>
              {activeVersion?.feedback_kind && (
                <span className="kind-badge">
                  {t.feedbackKinds[activeVersion.feedback_kind]}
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
                    alt={`${vCopy.label} v${activeVersion.version}`}
                    className="media-content"
                  />
                )
              ) : (
                <div className="media-placeholder">
                  <span className="placeholder-emoji" aria-hidden="true">
                    {meta.emoji}
                  </span>
                  <p>
                    <strong>v{activeVersion?.version ?? session.current_version}</strong>{" "}
                    {t.draftReadySuffix}
                  </p>
                  {activeVersion?.feedback && (
                    <p className="placeholder-sub">
                      {t.appliedRequestPrefix} “{activeVersion.feedback}”
                    </p>
                  )}
                </div>
              )}
            </div>

            {session.versions.length > 0 && (
              <div className="version-bar" aria-label={t.versionHistoryAria}>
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

            {vertical === "photo_4cut" && (
              <div className="slot-swap-section">
                <span className="slot-swap-label">{t.slotSwapLabel}</span>
                <div className="slot-swap-row">
                  {[1, 2, 3, 4].map((slot) => (
                    <button
                      key={slot}
                      type="button"
                      className="chip slot-swap-btn"
                      disabled={busy}
                      onClick={() => void handleQuickSlotSwap(slot)}
                    >
                      🔄 {t.slotSwapBtn(slot)}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="action-row">
              <button
                type="button"
                className="btn btn-primary"
                disabled={saving || !activeVersion?.output_url}
                onClick={handleSave}
              >
                {saving ? t.savingBtn : `💾 ${t.saveBtn}`}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={sharing || !activeVersion?.output_url}
                onClick={handleShare}
              >
                {sharing ? t.sharingBtn : `📤 ${t.shareBtn}`}
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={busy}
                onClick={handleReset}
              >
                {t.resetBtn}
              </button>
            </div>
          </div>

          <form className="card feedback-card" onSubmit={handleSendFeedback}>
            <div className="field-label-row">
              <label className="field-label" htmlFor={`feedback-${vertical}`}>
                {t.feedbackLabel}
              </label>
              <button
                type="button"
                className="autofill-btn"
                disabled={busy}
                onClick={fillNextFeedback}
              >
                ✨ {t.autoFillBtn}
              </button>
            </div>
            <div className="chip-row" aria-label={t.quickFeedbackAria}>
              {vCopy.quickFeedback.map((q) => (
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
                className="input"
                placeholder={t.feedbackPlaceholder}
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                onKeyDown={handleFeedbackKeyDown}
                disabled={busy}
              />
              <button
                type="submit"
                className="btn btn-secondary"
                disabled={busy || !feedback.trim()}
              >
                {busy ? t.feedbackSubmitBusy : t.feedbackSubmitIdle}
              </button>
            </div>
            {busy && <GenerationProgress vertical={vertical} lang={lang} mode="feedback" />}
          </form>
        </div>
      )}
    </section>
  );
}
