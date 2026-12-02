"""Vertical 3 — 시네마틱 (10–15s 9:16 H.264+AAC FFmpeg reel)."""
from .handler import CinematicHandler
from .music import MUSIC_CATALOG, MusicTrack, get_track_by_id, materialize_track_wav, select_track
from .renderer import REEL_SIZE, SlideInput, compute_ken_burns_filter, render_cinematic_reel, render_title_card_png

__all__ = [
    "CinematicHandler",
    "MUSIC_CATALOG",
    "MusicTrack",
    "get_track_by_id",
    "materialize_track_wav",
    "select_track",
    "REEL_SIZE",
    "SlideInput",
    "compute_ken_burns_filter",
    "render_cinematic_reel",
    "render_title_card_png",
]
