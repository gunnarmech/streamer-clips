import re
import subprocess

from clips import bestof
from clips.untertitel import Wort

SCHNITTE = [10, 14, 30, 33.5, 80, 95]


def test_segmente_grenzen():
    seg = bestof.segmente(SCHNITTE, 100, [], [], "VID")
    assert [(s["start"], s["ende"]) for s in seg] == [(10, 14), (14, 30), (80, 95)]


def test_heat_gewichtet():
    seg = bestof.segmente([5, 15, 25], 40, [], [(0, 10, 0.2), (10, 20, 1.0)], "VID")
    s = next(x for x in seg if x["start"] == 5)
    assert s["heat"] == 0.6


def test_ohne_heatmap_none():
    seg = bestof.segmente(SCHNITTE, 100, [], [], "VID")
    assert all(s["heat"] is None for s in seg)
    assert all(s["verwendet"] is False for s in seg)


def test_woerter_relativ_und_zugeordnet():
    seg = bestof.segmente(SCHNITTE, 100, [Wort(" Hallo ", 14.5, 15.0)], [], "VID")
    s = next(x for x in seg if x["start"] == 14)
    assert s["woerter"] == [["Hallo", 0.5, 1.0]]
    assert s["text"] == "Hallo"
    assert next(x for x in seg if x["start"] == 10)["woerter"] == []


def test_id_format():
    seg = bestof.segmente(SCHNITTE, 100, [], [], "8PO0IrU_hHI")
    s = next(x for x in seg if x["start"] == 14)
    assert s["id"] == "yt-8PO0IrU_hHI-14000"
    assert re.fullmatch(r"[A-Za-z0-9_-]+", s["id"])


def test_schnitte_parst_showinfo():
    err = ("[Parsed_showinfo_1 @ x] n:   0 pts: 1 pts_time:12.48 duration: 1\n"
           "[Parsed_showinfo_1 @ x] n:   1 pts: 2 pts_time:40 duration: 1\n")

    def lauf(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, "", err)

    assert bestof.schnitte(__import__("pathlib").Path("x.mp4"), lauf=lauf) == [12.48, 40.0]


def test_schnitte_ffmpeg_fehler():
    import pytest
    from pathlib import Path

    from clips.youtube import YoutubeFehler

    def lauf(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "kaputt")

    with pytest.raises(YoutubeFehler, match="kaputt"):
        bestof.schnitte(Path("x.mp4"), lauf=lauf)


def test_schnitte_ohne_ffmpeg(monkeypatch):
    import pytest
    from pathlib import Path

    from clips.youtube import YoutubeFehler

    monkeypatch.setattr(bestof.youtube, "ffmpeg_pfad", lambda: None)
    with pytest.raises(YoutubeFehler, match="ffmpeg"):
        bestof.schnitte(Path("x.mp4"))


def test_segmente_filtert_schnitte_ausserhalb():
    seg = bestof.segmente([-5, 0, 10, 14, 30, 100, 120], 100, [], [], "VID")
    assert [(s["start"], s["ende"]) for s in seg] == [(10, 14), (14, 30)]
