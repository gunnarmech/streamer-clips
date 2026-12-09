import re
import subprocess
from pathlib import Path

import pytest

from clips.gesicht import Box
from clips.ranking_render import Teil, kurztitel_saeubern, listen_zeilen, rendern_ranking, segment_ass, segment_filter, titel_groesse
from clips.untertitel import Wort
from clips.zuschnitt import crop_filter
from tests.test_schnitt import ffmpeg_pfad, info

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _teile(crop="crop=1080:608,scale=1080:940,setsar=1", quelle=Path("q.mp4")):
    return [
        Teil(platz=p, quelle=quelle, start=0.0, ende=5.0, kurztitel=f"Moment {p}", crop=crop, woerter=[])
        for p in (5, 4, 3, 2, 1)
    ]


def test_kurztitel_saeubern():
    s = kurztitel_saeubern('Pizza "Ananas": 🍍\x07')
    assert s == 'Pizza "Ananas":'
    lang = kurztitel_saeubern("x" * 50)
    assert lang.endswith("…") and len(lang) <= 32
    assert kurztitel_saeubern("") == "Moment"
    assert kurztitel_saeubern("🍍") == "Moment"


def test_liste_waechst_nach_oben():
    teile = _teile()
    assert listen_zeilen(teile, 5) == [(760, "5. Moment 5")]
    z = listen_zeilen(teile, 3)
    assert len(z) == 3
    assert z[0] == (760, "5. Moment 5")
    assert (632, "3. Moment 3") in z


def test_segment_filter_titel_gelb(tmp_path):
    teil = _teile()[2]
    zeilen = listen_zeilen(_teile(), 3)
    g = segment_filter(teil, "Top 5 Test Momente", zeilen, None, FONTS, tmp_path)
    assert g.count("fontcolor=yellow") == 1
    assert g.count("fontcolor=white") == 3
    assert "subtitles" not in g
    assert "textfile=" in g and g.endswith("[out]")
    g2 = segment_filter(teil, "T", zeilen, tmp_path / "x.ass", FONTS, tmp_path)
    assert "subtitles=" in g2


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_rendern_echt(tmp_path):
    ffmpeg = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30", "-f", "lavfi",
         "-i", "sine", "-t", "6", "-pix_fmt", "yuv420p", str(quelle)],
        check=True, capture_output=True,
    )
    crop = crop_filter(Box(240, 0, 1253, 1080), None, [], 1920, 1080)
    teile = _teile(crop=crop, quelle=quelle)
    teile[0].woerter = [Wort("Hallo", 0.5, 1.0), Wort("Welt", 1.1, 1.8)]
    ziel = tmp_path / "ranking.mp4"
    dauer = rendern_ranking(teile, "Top 5 Test Momente", ziel, ffmpeg)
    assert ziel.exists()
    assert dauer == pytest.approx(25.0, abs=0.5)
    i = info(ffmpeg, ziel)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", i)
    sek = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
    assert sek == pytest.approx(25.0, abs=0.5)
    assert "1080x1920" in i


def test_titel_groesse():
    from PIL import ImageFont

    assert titel_groesse("Top 5 Test Momente", FONTS) == 60
    lang = "Top 5 meistgesehene Trymacs Clips 2026 Teil 2"
    assert len(lang) >= 44
    gr = titel_groesse(lang, FONTS)
    assert gr < 60
    assert ImageFont.truetype(str(FONTS / "Montserrat-ExtraBold.ttf"), gr).getlength(lang) + 8 <= 1000
    assert titel_groesse("x" * 50, FONTS) < 60


def test_untertitel_mit_start_versatz(tmp_path):
    teil = _teile()[0]
    teil.start = 2.0
    teil.ende = 6.0
    teil.woerter = [Wort("Hallo", 2.5, 3.0)]
    pfad = segment_ass(teil, tmp_path)
    inhalt = pfad.read_text(encoding="utf-8")
    assert "Dialogue: 0,0:00:00.50,0:00:01.00" in inhalt
    assert "\\pos(540,1330)" in inhalt


@pytest.mark.skipif(ffmpeg_pfad() is None, reason="kein ffmpeg")
def test_langer_titel_rendert(tmp_path):
    ffmpeg = ffmpeg_pfad()
    quelle = tmp_path / "q.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30", "-t", "2",
         "-pix_fmt", "yuv420p", str(quelle)], check=True, capture_output=True)
    teil = _teile(quelle=quelle)[0]
    teil.ende = 1.0
    ziel = tmp_path / "t.mp4"
    rendern_ranking([teil], "Top 5 meistgesehene Trymacs Clips 2026 Teil 2", ziel, ffmpeg)
    assert ziel.exists()
