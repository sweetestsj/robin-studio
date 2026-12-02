"""Curated mood/BPM-tagged CC0 music catalog and deterministic WAV synthesizer for 시네마틱."""
from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class MusicTrack:
    """Metadata for a mood/BPM-tagged CC0 background music track."""

    id: str
    title_ko: str
    mood: str  # 'warm' | 'bright' | 'calm' | 'playful'
    bpm: int
    xfade_transition: str  # FFmpeg xfade transition name matched to theme
    license: str = "CC0-1.0"
    # MIDI-style base frequencies (Hz) for deterministic CC0 synth fallback
    chord_hz: tuple[float, ...] = (261.63, 329.63, 392.00, 523.25)


MUSIC_CATALOG: tuple[MusicTrack, ...] = (
    MusicTrack(
        id="warm_lullaby",
        title_ko="포근한 자장가",
        mood="warm",
        bpm=76,
        xfade_transition="fade",
        chord_hz=(261.63, 329.63, 392.00, 493.88),
    ),
    MusicTrack(
        id="sunny_picnic",
        title_ko="햇살 소풍",
        mood="bright",
        bpm=112,
        xfade_transition="smoothleft",
        chord_hz=(293.66, 369.99, 440.00, 587.33),
    ),
    MusicTrack(
        id="gentle_breeze",
        title_ko="잔잔한 바람",
        mood="calm",
        bpm=84,
        xfade_transition="dissolve",
        chord_hz=(220.00, 261.63, 329.63, 440.00),
    ),
    MusicTrack(
        id="playful_day",
        title_ko="신나는 하루",
        mood="playful",
        bpm=124,
        xfade_transition="wipeleft",
        chord_hz=(329.63, 415.30, 493.88, 659.25),
    ),
)

_MOOD_KEYWORDS: dict[str, tuple[str, ...]] = {
    "calm": ("잔잔", "고요", "차분", "바다", "바람", "감성", "calm", "soft"),
    "warm": ("포근", "따뜻", "잠", "저녁", "마무리", "자장가", "가족", "warm", "cozy"),
    "playful": ("신나", "장난", "놀이터", "뛰어", "경쾌", "웃음", "playful", "fun"),
    "bright": ("봄", "소풍", "햇살", "밝", "여행", "꽃", "여름", "bright", "sunny"),
}


def get_track_by_id(track_id: str) -> MusicTrack:
    for track in MUSIC_CATALOG:
        if track.id == track_id:
            return track
    return MUSIC_CATALOG[0]


def select_track(prompt: str, *, exclude_ids: set[str] | None = None) -> MusicTrack:
    """Pick the best mood/BPM-matched CC0 track for a Korean prompt."""
    excluded = exclude_ids or set()
    lowered = prompt.lower()

    preferred_mood: str | None = None
    for mood, keywords in _MOOD_KEYWORDS.items():
        if any(k in lowered for k in keywords):
            preferred_mood = mood
            break

    candidates = [t for t in MUSIC_CATALOG if t.id not in excluded]
    if not candidates:
        candidates = list(MUSIC_CATALOG)

    if preferred_mood:
        for track in candidates:
            if track.mood == preferred_mood:
                return track

    return candidates[0]


def materialize_track_wav(
    track: MusicTrack,
    duration_seconds: float,
    out_path: Path,
    *,
    sample_rate: int = 22050,
) -> Path:
    """Write a gentle, license-free CC0 polyphonic music-box WAV matching `track.bpm`."""
    total_samples = max(1, int(duration_seconds * sample_rate))
    beat_sec = 60.0 / max(40, track.bpm)
    notes = track.chord_hz

    frames = bytearray()
    for i in range(total_samples):
        t = i / sample_rate
        beat_idx = int(t / beat_sec)
        beat_pos = (t % beat_sec) / beat_sec

        # Soft bell-like envelope per beat + warm sustained root pad
        env = math.exp(-3.2 * beat_pos) * min(1.0, beat_pos * 24.0)
        melody_freq = notes[beat_idx % len(notes)]
        root_freq = notes[0] * 0.5

        sample = (
            0.22 * env * math.sin(2.0 * math.pi * melody_freq * t)
            + 0.08 * env * math.sin(4.0 * math.pi * melody_freq * t)
            + 0.14 * math.sin(2.0 * math.pi * root_freq * t)
        )
        clamped = max(-0.95, min(0.95, sample))
        frames.extend(struct.pack("<h", int(clamped * 32767)))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return out_path
