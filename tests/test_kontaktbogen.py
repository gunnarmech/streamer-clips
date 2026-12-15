import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from clips import youtube  # noqa: E402
import kontaktbogen  # noqa: E402


def _testvideo(pfad: Path, sekunden: int = 10) -> Path:
    ffmpeg = youtube.ffmpeg_pfad()
    if not ffmpeg:
        pytest.skip("ffmpeg nicht gefunden")
    r = subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i",
         f"testsrc=duration={sekunden}:size=320x180:rate=25", "-pix_fmt", "yuv420p", str(pfad)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    return pfad


def test_kontaktbogen_raster(tmp_path):
    from PIL import Image

    video = _testvideo(tmp_path / "t.mp4")
    png = kontaktbogen.bauen(video, tmp_path / "ziel")
    assert png.suffix == ".png" and png.exists()
    with Image.open(png) as bild:
        breite, hoehe = bild.size
    # 10 s alle 2 s ergibt 5 Kacheln in einer Reihe; Kachelhoehe aus dem 16:9-Bild plus Beschriftung
    assert breite == 5 * kontaktbogen.KACHEL_B
    assert hoehe == 136 + kontaktbogen.BESCHRIFTUNG  # 240 * 180 / 320 = 135, auf gerade Hoehe 136


def test_kontaktbogen_mehrere_reihen(tmp_path):
    from PIL import Image

    video = _testvideo(tmp_path / "t.mp4", sekunden=30)  # 15 Kacheln
    png = kontaktbogen.bauen(video, tmp_path / "ziel")
    with Image.open(png) as bild:
        breite, hoehe = bild.size
    assert breite == kontaktbogen.SPALTEN * kontaktbogen.KACHEL_B
    assert hoehe == 3 * (136 + kontaktbogen.BESCHRIFTUNG)


def test_kontaktbogen_ohne_bilder_fehler(tmp_path):
    kaputt = tmp_path / "kaputt.mp4"
    kaputt.write_bytes(b"kein video")
    with pytest.raises(RuntimeError):
        kontaktbogen.bauen(kaputt, tmp_path / "ziel")
