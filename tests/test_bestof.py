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


# ---- Task 4: Kandidaten und Auswahl ----
from pathlib import Path

from clips import speicher, vorschlag
from clips.moment import Bewertung

EINTRAG = {"titel": "Best of Trymacs", "segmente": []}
ANALYSE = {"layout": {"art": "vollbild", "gesichter": [], "spannen": []},
           "thumbnail_url": "http://t/x.jpg", "asset_url": "http://t/x.mp4"}


def _seg(i, heat, start=0.0, ende=15.0, text="", woerter=None):
    return {"id": f"yt-V-{i}", "start": start, "ende": ende, "heat": heat, "text": text,
            "woerter": woerter or [], "verwendet": False}


def _bew(punkte=5, start=0.0, moment=5.0, ende=12.0):
    return Bewertung(punkte, True, "worum", "Kurzer Titel", "rage", start, moment, ende, "")


def _kand(n, heats, punkte=None, **kw):
    segs = [_seg(i, heats[i], **kw) for i in range(n)]
    bew = {s["id"]: _bew(punkte[i] if punkte else 5) for i, s in enumerate(segs)}
    analysen = {s["id"]: ANALYSE for s in segs}
    return bestof.kandidaten(dict(EINTRAG, segmente=segs), "V", bew, analysen)


def test_doppelt_sechs_woerter():
    verw = [["a", "b", "c", "d", "e", "f", "g"]]
    assert bestof.doppelt({"id": "x", "text": "x B c d E f g y"}, verw, set()) is True
    assert bestof.doppelt({"id": "x", "text": "a b c d e y"}, verw, set()) is False


def test_doppelt_id():
    assert bestof.doppelt({"id": "yt-V-1", "text": ""}, [], {"yt-V-1"}) is True
    assert bestof.doppelt({"id": "yt-V-2", "text": ""}, [], {"yt-V-1"}) is False


def test_verwendete_texte():
    index = {"V": {"segmente": [dict(_seg(1, 0.1, text="Hallo, Welt!"), verwendet=True),
                                _seg(2, 0.1, text="nein")]}}
    assert bestof.verwendete_texte(index) == [["hallo", "welt"]]


def test_woerter_aus_index():
    w = bestof.woerter_aus_index([["Hi", 0.5, 1.0]])
    assert w == [Wort("Hi", 0.5, 1.0)]


def test_rang_nach_heat_dann_punkte():
    k = _kand(7, [0.5, 0.9, 0.9, 0.1, 0.3, 0.2, 0.4], punkte=[5, 3, 8, 5, 5, 5, 5])
    plaetze, ersatz, min_gesamt = bestof.auswaehlen_bestof(k)
    assert plaetze[-1]["id"] == "yt-V-2"  # gleicher heat, mehr Punkte
    assert plaetze[-2]["id"] == "yt-V-1"


def test_ohne_heatmap_nach_punkten():
    k = _kand(7, [None] * 7, punkte=[1, 9, 2, 8, 3, 7, 4])
    plaetze, ersatz, min_gesamt = bestof.auswaehlen_bestof(k)
    assert plaetze[-1]["punkte"] == 9
    assert [p["punkte"] for p in plaetze] == sorted(p["punkte"] for p in plaetze)
    assert all(p["heat"] is None for p in plaetze)


def test_ohne_bewertung_rueckfallgrenzen():
    seg = _seg(1, 0.5, 10.0, 50.0)
    k = bestof.kandidaten(dict(EINTRAG, segmente=[seg]), "V", None, {seg["id"]: ANALYSE})
    assert len(k) == 1
    assert k[0]["kontext_start"] == 0 and k[0]["reaktion_ende"] == 25
    assert k[0]["start"] == 0 and k[0]["ende"] == 25 and k[0]["dauer"] == 40
    assert k[0]["punkte"] == 0


def test_kandidat_felder():
    k = _kand(1, [0.5], start=65.0, ende=80.0)[0]
    assert set(vorschlag.GESPEICHERT) <= set(k)
    assert k["quelle"] == "youtube" and k["video"] == "V" and k["offset"] == 65.0
    assert k["titel"] == "Best of Trymacs ab 01:05"
    assert k["views"] == 500 and k["dauer"] == 15.0 and k["heat"] == 0.5
    assert k["layout"] == ANALYSE["layout"] and k["thumbnail_url"] == "http://t/x.jpg"


def test_kandidat_hat_asset_url():
    assert _kand(1, [0.5])[0]["asset_url"] == "http://t/x.mp4"


def test_segment_ohne_analyse_entfaellt():
    seg = _seg(1, 0.5)
    assert bestof.kandidaten(dict(EINTRAG, segmente=[seg]), "V", None, {}) == []


def test_schwelle_gilt_nicht():
    k = _kand(6, [0.9, 0.8, 0.7, 0.6, 0.5, 0.4], punkte=[2] * 6)
    assert bestof.auswaehlen_bestof(k) is not None


def test_plaetze_aufsteigend_platz1_hoechster_heat():
    k = _kand(9, [0.1 * i for i in range(1, 10)])
    plaetze, ersatz, min_gesamt = bestof.auswaehlen_bestof(k)
    heats = [p["heat"] for p in plaetze]
    assert heats == sorted(heats) and len(plaetze) == 5
    assert plaetze[-1]["heat"] == 0.9
    assert len(ersatz) == 3 and not {p["id"] for p in plaetze} & {e["id"] for e in ersatz}


def test_zu_wenig_kandidaten_none():
    assert bestof.auswaehlen_bestof(_kand(4, [0.1, 0.2, 0.3, 0.4])) is None


def test_analysieren_laedt_hoch_und_loescht(tmp_path, monkeypatch):
    hochgeladen = []
    tags = []

    def laden(vid, a, e, ziel, lauf=None):
        Path(ziel).write_bytes(b"video")
        return ziel

    def hoch(pfad, repo, tag="clips"):
        hochgeladen.append((pfad.name, repo))
        tags.append(tag)
        return f"http://u/{pfad.name}"

    class _Lay:
        art, gesichter, spannen = "vollbild", (), ()

    monkeypatch.setattr(bestof.youtube, "abschnitt_laden", laden)
    monkeypatch.setattr(bestof.youtube, "ffmpeg_pfad", lambda: "ffmpeg")
    monkeypatch.setattr(bestof.erkennung, "finden", lambda p: ([], 1920, 1080))
    monkeypatch.setattr(bestof.layout_modul, "einordnen", lambda g, b, h: _Lay())
    monkeypatch.setattr(speicher, "hochladen", hoch)

    def lauf(cmd, **kw):
        Path(cmd[-1]).write_bytes(b"jpg")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    a = bestof.analysieren(_seg(1, 0.5), "V", tmp_path, "o/r", lauf=lauf)
    assert a["thumbnail_url"] == "http://u/bestof-yt-V-1.jpg"
    assert a["asset_url"] == "http://u/bestof-yt-V-1.mp4"
    assert a["layout"] == {"art": "vollbild", "gesichter": [], "spannen": []}
    assert [n for n, _ in hochgeladen] == ["bestof-yt-V-1.mp4", "bestof-yt-V-1.jpg"]
    # Eigenes Release: archiv.yml raeumt `clips` nach 4 Tagen auf, `bestof` bleibt liegen.
    assert tags == ["bestof", "bestof"] and bestof.BESTOF_RELEASE == "bestof"
    assert list(tmp_path.iterdir()) == []


def test_analysieren_youtubefehler_none(tmp_path, monkeypatch):
    def laden(*a, **k):
        raise bestof.youtube.YoutubeFehler("x")

    monkeypatch.setattr(bestof.youtube, "abschnitt_laden", laden)
    assert bestof.analysieren(_seg(1, 0.5), "V", tmp_path, "o/r") is None


def test_analysieren_eigene_hochladen_funktion(tmp_path, monkeypatch):
    """Die Probe haelt Dateien lokal: eine eigene hochladen-Funktion ersetzt speicher.hochladen."""
    def laden(vid, a, e, ziel, lauf=None):
        Path(ziel).write_bytes(b"video")
        return ziel

    class _Lay:
        art, gesichter, spannen = "vollbild", (), ()

    monkeypatch.setattr(bestof.youtube, "abschnitt_laden", laden)
    monkeypatch.setattr(bestof.youtube, "ffmpeg_pfad", lambda: "ffmpeg")
    monkeypatch.setattr(bestof.erkennung, "finden", lambda p: ([], 1920, 1080))
    monkeypatch.setattr(bestof.layout_modul, "einordnen", lambda g, b, h: _Lay())
    monkeypatch.setattr(
        speicher, "hochladen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Upload"))
    )

    def lauf(cmd, **kw):
        Path(cmd[-1]).write_bytes(b"jpg")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    aufrufe = []

    def eigene(pfad, repo):
        aufrufe.append((pfad.name, repo))
        return f"lokal/{pfad.name}"

    a = bestof.analysieren(_seg(1, 0.5), "V", tmp_path, "o/r", lauf=lauf, hochladen=eigene)
    assert a["asset_url"] == "lokal/bestof-yt-V-1.mp4"
    assert a["thumbnail_url"] == "lokal/bestof-yt-V-1.jpg"
    assert aufrufe == [("bestof-yt-V-1.mp4", "o/r"), ("bestof-yt-V-1.jpg", "o/r")]


def _kurz_kandidaten(n, dauer, heat0=0.9):
    segs = [_seg(i, round(heat0 - 0.05 * i, 2), 0.0, dauer) for i in range(n)]
    analysen = {s["id"]: ANALYSE for s in segs}
    return bestof.kandidaten(dict(EINTRAG, segmente=segs), "V", None, analysen)


def test_auswahl_kurz_rueckfall():
    k = _kurz_kandidaten(5, 8.0)
    plaetze, ersatz, min_gesamt = bestof.auswaehlen_bestof(k)
    assert min_gesamt == bestof.BESTOF_MIN_KURZ == 30.0
    assert len(plaetze) == 5


def test_auswahl_lang_bevorzugt():
    k = _kurz_kandidaten(5, 15.0)
    plaetze, ersatz, min_gesamt = bestof.auswaehlen_bestof(k)
    assert min_gesamt == 61.5


def test_auswahl_unter_kurzgrenze_none():
    assert bestof.auswaehlen_bestof(_kurz_kandidaten(5, 5.0)) is None
