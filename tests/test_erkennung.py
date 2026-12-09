import subprocess

from clips.erkennung import erkennen, finden, gruppen
from clips.gesicht import Box
from tests.test_schnitt import ffmpeg_pfad

import pytest


def test_gruppen_zwei_personen():
    bilder = [[Box(400, 300, 160, 160), Box(1400, 320, 150, 150)] for _ in range(10)]
    g = gruppen(bilder, 1920, 1080)
    assert len(g) == 2 and all(x.anteil == 1.0 for x in g)


def test_gruppen_filtert_selten_und_klein():
    bilder = [[Box(400, 300, 160, 160)] if i < 3 else [Box(1600, 800, 30, 30)] for i in range(10)]
    assert gruppen(bilder, 1920, 1080) == []


def test_gruppen_leer():
    assert gruppen([], 1920, 1080) == []


def test_finden_fehler_gibt_leer(tmp_path):
    assert finden(tmp_path / "fehlt.mp4") == ([], 0, 0)


def test_erkennen_leeres_video(tmp_path):
    ffmpeg = ffmpeg_pfad()
    if not ffmpeg:
        pytest.skip("kein ffmpeg")
    video = tmp_path / "schwarz.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=black:size=1280x720:rate=30", "-t", "2",
         "-pix_fmt", "yuv420p", str(video)],
        check=True, capture_output=True,
    )
    boxen, b, h = erkennen(video)
    assert (b, h) == (1280, 720) and len(boxen) >= 3 and all(bild == [] for bild in boxen)


def test_finden_fehler_meldet_typ_auf_stderr(tmp_path, capsys):
    finden(tmp_path / "fehlt.mp4")
    assert "Erkennung fehlgeschlagen:" in capsys.readouterr().err


def test_gruppen_spanne_aus_perzentilen():
    bilder = [[Box(400, 300, 160, 160)]] * 7 + [[Box(400, 80, 160, 160)]] * 3
    (gr,) = gruppen(bilder, 1920, 1080)
    assert gr.spanne == (80, 460)
