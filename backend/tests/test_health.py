from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def make_client(monkeypatch):
    monkeypatch.setenv("ROBIN_FONTS_DIR", str(FONTS_DIR))
    from app.config import get_settings

    get_settings.cache_clear()
    return TestClient(create_app())


def test_health_returns_ok(monkeypatch):
    r = make_client(monkeypatch).get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_all_bundled_fonts_present(monkeypatch):
    r = make_client(monkeypatch).get("/health/fonts")
    assert r.status_code == 200
    assert all(r.json()["fonts"].values())


def test_missing_fonts_dir_reports_false(monkeypatch, tmp_path):
    monkeypatch.setenv("ROBIN_FONTS_DIR", str(tmp_path))
    from app.config import get_settings

    get_settings.cache_clear()
    r = TestClient(create_app()).get("/health/fonts")
    assert not any(r.json()["fonts"].values())
    get_settings.cache_clear()


def test_bundled_fonts_render_hangul():
    from PIL import ImageFont

    for f in FONTS_DIR.glob("*.[to]tf"):
        font = ImageFont.truetype(str(f), 40)
        assert font.getmask("로빈네컷").getbbox() is not None, f.name


def test_font_licenses_bundled():
    for name in ("Gaegu", "Jua", "Pretendard"):
        assert (FONTS_DIR / f"{name}-OFL.txt").is_file()
