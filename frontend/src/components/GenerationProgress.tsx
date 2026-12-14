import { useEffect, useState } from "react";
import { Lang, UI_STRINGS } from "../i18n";
import type { VerticalId } from "../types/studio";

interface GenerationProgressProps {
  vertical: VerticalId;
  lang: Lang;
  mode: "draft" | "feedback";
}

interface StageTiming {
  atSeconds: number;
  percent: number;
  emoji: string;
}

const STAGE_TIMINGS: Record<VerticalId, readonly StageTiming[]> = {
  robin_4cut: [
    { atSeconds: 0, percent: 18, emoji: "🔍" },
    { atSeconds: 3.0, percent: 42, emoji: "✍️" },
    { atSeconds: 7.5, percent: 70, emoji: "🎨" },
    { atSeconds: 15.0, percent: 90, emoji: "✨" },
  ],
  photo_4cut: [
    { atSeconds: 0, percent: 28, emoji: "🔍" },
    { atSeconds: 1.5, percent: 64, emoji: "📸" },
    { atSeconds: 3.2, percent: 92, emoji: "✨" },
  ],
  card_news: [
    { atSeconds: 0, percent: 26, emoji: "🔍" },
    { atSeconds: 2.5, percent: 60, emoji: "✍️" },
    { atSeconds: 5.5, percent: 90, emoji: "🖼️" },
  ],
  cinematic: [
    { atSeconds: 0, percent: 22, emoji: "🔍" },
    { atSeconds: 2.8, percent: 52, emoji: "🎵" },
    { atSeconds: 5.5, percent: 84, emoji: "🎬" },
  ],
};

export function GenerationProgress({ vertical, lang, mode }: GenerationProgressProps) {
  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    const started = Date.now();
    setElapsedMs(0);
    const id = window.setInterval(() => {
      setElapsedMs(Date.now() - started);
    }, 250);
    return () => window.clearInterval(id);
  }, [vertical, mode]);

  const t = UI_STRINGS[lang];
  const timings = STAGE_TIMINGS[vertical];
  const labels = mode === "feedback" ? t.progressFeedback : t.progressStages[vertical];
  const elapsedSec = elapsedMs / 1000;

  let activeIdx = 0;
  for (let i = 0; i < timings.length; i += 1) {
    if (elapsedSec >= (timings[i]?.atSeconds ?? 0)) {
      activeIdx = i;
    }
  }
  const clampedIdx = Math.min(activeIdx, labels.length - 1);
  const currentTiming = timings[Math.min(clampedIdx, timings.length - 1)]!;
  // Gentle continuous creep inside the final stage up to 96% so the bar never feels frozen
  const nextTiming = timings[clampedIdx + 1];
  let progressPct = currentTiming.percent;
  if (nextTiming) {
    const span = Math.max(0.5, nextTiming.atSeconds - currentTiming.atSeconds);
    const frac = Math.min(1, Math.max(0, (elapsedSec - currentTiming.atSeconds) / span));
    progressPct = currentTiming.percent + frac * (nextTiming.percent - currentTiming.percent) * 0.7;
  } else {
    const extra = Math.min(6, (elapsedSec - currentTiming.atSeconds) * 0.4);
    progressPct = Math.min(96, currentTiming.percent + extra);
  }

  const secondsText = lang === "ko" ? `${Math.floor(elapsedSec)}초` : `${Math.floor(elapsedSec)}s`;

  return (
    <div className="progress-panel" role="status" aria-live="polite">
      <div className="progress-top">
        <div className="progress-spinner-wrap" aria-hidden="true">
          <span className="progress-spinner" />
          <span className="progress-emoji">{currentTiming.emoji}</span>
        </div>
        <div className="progress-copy">
          <p className="progress-message">{labels[clampedIdx]}</p>
          <div className="progress-meta">
            <span className="progress-dots" aria-hidden="true">
              {labels.map((_, idx) => (
                <span
                  key={idx}
                  className={`progress-dot ${idx <= clampedIdx ? "done" : ""} ${idx === clampedIdx ? "current" : ""}`}
                />
              ))}
            </span>
            <span className="progress-elapsed">{secondsText}</span>
          </div>
        </div>
      </div>
      <div className="progress-track" aria-hidden="true">
        <div className="progress-fill" style={{ width: `${Math.round(progressPct)}%` }} />
      </div>
    </div>
  );
}
