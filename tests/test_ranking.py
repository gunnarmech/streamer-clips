import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from clips import bauen as bauen_modul
from clips import ranking, upload
from clips.ranking import auswahl_lesen, lauf, teile_bauen
from clips.ranking_render import Teil, dateidauer, rendern_ranking
from clips.untertitel import Wort
from clips.zustand import Zustand
from tests.test_schnitt import ffmpeg_pfad

JETZT = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)


def kandidat(i, **extra):
    k = {
        "id": f"c{i}", "titel": f"Clip {i}", "views": 100 * i, "thumbnail_url": "https://x/t.jpg",
        "dauer": 14.0, "kurztitel": f"Kurz {i}", "kategorie": "rage", "start": 0.0, "ende": 12.4,
        "spitzen": [3.0, 9.0], "gesicht": [100, 50, 80, 80],
    }
    k.update(extra)
    return k


def ranking_dict(status="vorgeschlagen"):
    return {
        "login": "trymacs", "format": "rage", "titel": "Top 5 Trymacs Rage Momente",
        "teil": 1, "jahr": None, "status": status, "erstellt": JETZT.isoformat(),
        "plaetze": [kandidat(i) for i in range(1, 6)],
        "ersatz": [kandidat(6), kandidat(7)],
    }


def auswahl():
    return [{"clip": f"c{i}", "kurztitel": f"Neu {i}"} for i in (3, 1, 5, 2, 7)]


class Spuren:
    def __init__(self, dauer=70.0, bauen_fehler=None, render_fehler=None):
        self.dauer = dauer
        self.bauen_fehler = bauen_fehler
        self.render_fehler = render_fehler
        self.render_aufrufe = 0
        self.uploads = []
        self.meldungen = []
        self.hinweise = []
        self.status_beim_bauen = None

    def teile_bauen(self, a, r):
        self.status_beim_bauen = r["status"]
        if self.bauen_fehler:
            raise self.bauen_fehler
        return ["teil"]

    def rendern(self, teile, titel, ziel):
        self.render_aufrufe += 1
        if self.render_fehler:
            raise self.render_fehler
        return self.dauer

    def hochladen(self, pfad):
        self.uploads.append(pfad)
        return "https://x/r-r1.mp4"

    def melden(self, titel, text):
        self.meldungen.append((titel, text))

    def hinweis(self, titel, text):
        self.hinweise.append((titel, text))

    def lauf(self, z, tmp_path, a=None):
        return lauf(
            "r1", a if a is not None else auswahl(), z, JETZT, self.teile_bauen, self.rendern,
            self.hochladen, self.melden, self.hinweis, tmp_path,
        )


def zustand(status="vorgeschlagen"):
    return Zustand(rankings={"r1": ranking_dict(status)})


def test_rendern_bucht_clip(tmp_path):
    s = Spuren(dauer=70.0)
    z = s.lauf(zustand(), tmp_path)
    c = z.clips["r-r1"]
    assert c["status"] == "gemeldet" and c["art"] == "ranking"
    assert c["login"] == "trymacs" and c["titel"] == "Top 5 Trymacs Rage Momente"
    assert c["views"] == 300 + 100 + 500 + 200 + 700
    assert c["heiss"] is False and c["moment"] == "r-r1"
    assert c["asset_url"] == "https://x/r-r1.mp4"
    assert c["erstellt"] == JETZT.isoformat() and c["gemeldet_am"] == JETZT.isoformat()
    r = z.rankings["r1"]
    assert r["status"] == "fertig"
    assert [k["id"] for k in r["plaetze"]] == ["c3", "c1", "c5", "c2", "c7"]
    assert [k["kurztitel"] for k in r["plaetze"]] == [f"Neu {i}" for i in (3, 1, 5, 2, 7)]
    assert r["ersatz"] == []
    assert s.status_beim_bauen == "rendern"
    assert len(s.meldungen) == 1 and s.hinweise == []
    titel, text = s.meldungen[0]
    assert titel == "Ranking fertig: Top 5 Trymacs Rage Momente"
    assert text == "70 s, 5 Clips"


def test_rendern_schon_fertig(tmp_path):
    s = Spuren()
    z = s.lauf(zustand("fertig"), tmp_path)
    assert s.render_aufrufe == 0 and s.uploads == [] and s.meldungen == []
    assert len(s.hinweise) == 1 and "schon fertig" in s.hinweise[0][1] + s.hinweise[0][0]
    assert "r-r1" not in z.clips


def test_download_fehler_kein_video(tmp_path):
    s = Spuren(bauen_fehler=bauen_modul.DownloadFehler("kaputt"))
    z = zustand()
    alt = json.loads(json.dumps(z.rankings["r1"]))
    z = s.lauf(z, tmp_path)
    assert z.rankings["r1"]["status"] == "vorgeschlagen"
    assert z.rankings["r1"]["plaetze"] == alt["plaetze"]
    assert z.rankings["r1"]["ersatz"] == alt["ersatz"]
    assert len(s.hinweise) == 1 and s.uploads == [] and s.meldungen == []
    assert "r-r1" not in z.clips


def test_renderfehler_stellt_zurueck(tmp_path):
    s = Spuren(render_fehler=RuntimeError("ffmpeg"))
    z = s.lauf(zustand(), tmp_path)
    assert z.rankings["r1"]["status"] == "vorgeschlagen"
    assert len(z.rankings["r1"]["plaetze"]) == 5 and len(z.rankings["r1"]["ersatz"]) == 2
    assert len(s.hinweise) == 1 and s.uploads == [] and "r-r1" not in z.clips


def test_dauer_ausserhalb(tmp_path):
    s = Spuren(dauer=55.0)
    z = s.lauf(zustand(), tmp_path)
    assert z.rankings["r1"]["status"] == "fehler"
    assert len(s.hinweise) == 1 and "55" in s.hinweise[0][0] + s.hinweise[0][1]
    assert s.uploads == [] and "r-r1" not in z.clips


@pytest.mark.parametrize("dauer", [61.0, 90.0])
def test_dauer_grenzen_gelten(tmp_path, dauer):
    z = Spuren(dauer=dauer).lauf(zustand(), tmp_path)
    assert z.rankings["r1"]["status"] == "fertig"


def test_melden_fehler_buchungsstand(tmp_path):
    s = Spuren()

    def kaputt(titel, text):
        raise RuntimeError("ntfy")

    s.melden = kaputt
    z = s.lauf(zustand(), tmp_path)
    # Asset ist hochgeladen und gebucht; die Meldung scheiterte: Clip "fehler", genau ein Hinweis
    assert z.clips["r-r1"]["status"] == "fehler"
    assert z.clips["r-r1"]["asset_url"] == "https://x/r-r1.mp4"
    assert len(s.hinweise) == 1


def test_unbekannte_ranking_id(tmp_path):
    s = Spuren()
    z = Zustand()
    z = s.lauf(z, tmp_path)
    assert len(s.hinweise) == 1 and s.render_aufrufe == 0


def test_auswahl_lesen_gueltig():
    text = json.dumps(auswahl())
    assert [a["clip"] for a in auswahl_lesen(text, ranking_dict())] == ["c3", "c1", "c5", "c2", "c7"]


@pytest.mark.parametrize("a", [
    [{"clip": "c1", "kurztitel": "A"}] * 5,                                         # doppelt
    [{"clip": f"c{i}", "kurztitel": "A"} for i in range(1, 5)],                     # nur vier
    [{"clip": f"x{i}", "kurztitel": "A"} for i in range(1, 6)],                     # unbekannt
    [{"clip": f"c{i}", "kurztitel": ""} for i in range(1, 6)],                      # leer
    [{"clip": f"c{i}", "kurztitel": "x" * 33} for i in range(1, 6)],                # zu lang
    [{"clip": f"c{i}", "kurztitel": "a\x00b"} for i in range(1, 6)],                # Steuerzeichen
    [{"clip": f"c{i}"} for i in range(1, 6)],                                       # ohne Kurztitel
    [{"clip": i, "kurztitel": "A"} for i in range(1, 6)],                           # falscher Typ
])
def test_auswahl_lesen_ungueltig(a):
    with pytest.raises(ValueError):
        auswahl_lesen(json.dumps(a), ranking_dict())


def test_auswahl_lesen_kein_json_ohne_eingabe_im_text():
    with pytest.raises(ValueError) as e:
        auswahl_lesen("geheim{nicht json", ranking_dict())
    assert "geheim" not in str(e.value)


def test_auswahl_lesen_doppelte_clip_id():
    a = [{"clip": "c1", "kurztitel": "A"}, {"clip": "c1", "kurztitel": "B"}] + [
        {"clip": f"c{i}", "kurztitel": "A"} for i in (2, 3, 4)
    ]
    with pytest.raises(ValueError):
        auswahl_lesen(json.dumps(a), ranking_dict())


def test_upload_kennt_ranking(tmp_path, monkeypatch):
    z = Zustand(clips={"r-r1": {"status": "gemeldet", "asset_url": "https://x/r-r1.mp4"}})
    abgerufen = []

    class Antwort:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"video"

    def get(url, **kw):
        abgerufen.append(url)
        return Antwort()

    monkeypatch.setattr(upload.requests, "get", get)
    pfad = upload.asset_lader(z, tmp_path)("r-r1")
    assert abgerufen == ["https://x/r-r1.mp4"]
    assert pfad.read_bytes() == b"video"


def test_teile_bauen_und_rendern_echt(tmp_path, monkeypatch):
    ffmpeg = ffmpeg_pfad()
    if ffmpeg is None:
        pytest.skip("kein ffmpeg")
    roh = tmp_path / "roh"
    roh.mkdir()

    def laden(clip, ordner):
        ziel = Path(ordner) / f"{clip.id}-roh.mp4"
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30", "-f", "lavfi",
             "-i", "sine", "-t", "13", "-pix_fmt", "yuv420p", str(ziel)],
            check=True, capture_output=True,
        )
        return ziel

    monkeypatch.setattr(bauen_modul, "laden", laden)
    monkeypatch.setattr(
        ranking, "transkribieren", lambda pfad: [Wort("Hallo", 0.5, 1.0), Wort("Welt", 5.0, 5.5)]
    )
    r = ranking_dict()
    r["plaetze"] = [kandidat(i, gesicht=[200, 80, 60, 60] if i != 2 else None) for i in range(1, 6)]
    a = [{"clip": f"c{i}", "kurztitel": f"Neu {i}"} for i in (5, 4, 3, 2, 1)]
    teile = teile_bauen(a, r, tmp_path / "arbeit")
    assert [t.platz for t in teile] == [5, 4, 3, 2, 1]
    assert [t.kurztitel for t in teile] == [f"Neu {i}" for i in (5, 4, 3, 2, 1)]
    assert all(4.0 <= t.ende - t.start <= 25.0 for t in teile)
    assert 61.0 <= sum(t.ende - t.start for t in teile) <= 90.0
    assert teile[3].crop.startswith("crop=") and "scale=w=" not in teile[3].crop  # ohne Gesicht kein Zoom
    assert "scale=w=" in teile[0].crop  # mit Gesicht und Spitzen Zoom
    assert teile[0].woerter[1].start == 5.0  # absolute Zeiten
    ziel = tmp_path / "r.mp4"
    dauer = rendern_ranking(teile, "Top 5 Test Momente", ziel, ffmpeg)
    assert ziel.exists() and 61.0 <= dauer <= 90.0
    assert dauer == pytest.approx(dateidauer(ziel))


def test_gesamt_einpassen_kuerzt_und_verlaengert():
    kurz = ranking._gesamt_einpassen([(0.0, 12.0)] * 5, [14.0] * 5)
    assert 61.0 <= sum(e - s for s, e in kurz) <= 90.0
    lang = ranking._gesamt_einpassen([(0.0, 20.0)] * 5, [25.0] * 5)
    assert 61.0 <= sum(e - s for s, e in lang) <= 90.0
    ok = [(0.0, 14.0)] * 5
    assert ranking._gesamt_einpassen(ok, [20.0] * 5) == ok


def test_abbruch_beim_rendern_stellt_zurueck(tmp_path):
    s = Spuren(render_fehler=KeyboardInterrupt())
    z = zustand()
    alt = json.loads(json.dumps(z.rankings["r1"]))
    with pytest.raises(KeyboardInterrupt):
        s.lauf(z, tmp_path)
    r = z.rankings["r1"]
    assert r["status"] == "vorgeschlagen"
    assert r["plaetze"] == alt["plaetze"] and r["ersatz"] == alt["ersatz"]
    assert len(s.hinweise) == 1 and s.uploads == [] and "r-r1" not in z.clips


def test_status_rendern_wird_nicht_vorab_gesichert():
    import inspect

    assert "sichern" not in inspect.signature(lauf).parameters


def test_clip_schon_in_anderem_ranking_kein_render(tmp_path):
    for status in ("fertig", "rendern"):
        s = Spuren()
        z = zustand()
        z.rankings["r0"] = {**ranking_dict(status), "plaetze": [kandidat(3)], "ersatz": []}
        z = s.lauf(z, tmp_path)
        assert s.render_aufrufe == 0 and s.uploads == [] and s.meldungen == []
        assert z.rankings["r1"]["status"] == "vorgeschlagen"
        assert len(z.rankings["r1"]["plaetze"]) == 5 and len(z.rankings["r1"]["ersatz"]) == 2
        assert len(s.hinweise) == 1 and "Clip schon in Ranking r0" in s.hinweise[0][1]
        assert "r-r1" not in z.clips


def test_andere_rankings_ohne_ueberschneidung_oder_nicht_gerendert_stoeren_nicht(tmp_path):
    s = Spuren()
    z = zustand()
    z.rankings["r0"] = {**ranking_dict("fertig"), "plaetze": [kandidat(40)], "ersatz": []}
    z.rankings["r9"] = {**ranking_dict("vorgeschlagen")}  # nur vorgeschlagen: zaehlt nicht
    z = s.lauf(z, tmp_path)
    assert z.rankings["r1"]["status"] == "fertig" and s.hinweise == []


def _testvideo(ffmpeg, ziel, sekunden):
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30", "-f", "lavfi",
         "-i", "sine", "-t", str(sekunden), "-pix_fmt", "yuv420p", str(ziel)],
        check=True, capture_output=True,
    )
    return ziel


def test_rendern_liefert_gemessene_dauer_nicht_die_sollzeiten(tmp_path):
    from clips.zuschnitt import crop_filter, grundausschnitt

    ffmpeg = ffmpeg_pfad()
    if ffmpeg is None:
        pytest.skip("kein ffmpeg")
    quelle = _testvideo(ffmpeg, tmp_path / "q.mp4", 13)
    crop = crop_filter(grundausschnitt(640, 360, None), None, [], 640, 360)
    # Sollzeit 0 bis 20 s je Teil, die Quelle hat nur 13 s: Summe der Sollzeiten waere 100 s.
    teile = [Teil(platz=p, quelle=quelle, start=0.0, ende=20.0, kurztitel=f"T{p}", crop=crop, woerter=[])
             for p in range(5, 0, -1)]
    ziel = tmp_path / "r.mp4"
    dauer = rendern_ranking(teile, "Top 5 Test Momente", ziel, ffmpeg)
    assert dauer == pytest.approx(dateidauer(ziel))
    assert 60.0 <= dauer <= 70.0


def test_teile_bauen_fenster_enden_an_echter_dateidauer(tmp_path, monkeypatch):
    ffmpeg = ffmpeg_pfad()
    if ffmpeg is None:
        pytest.skip("kein ffmpeg")
    monkeypatch.setattr(
        bauen_modul, "laden", lambda clip, ordner: _testvideo(ffmpeg, Path(ordner) / f"{clip.id}.mp4", 13)
    )
    monkeypatch.setattr(ranking, "transkribieren", lambda pfad: [Wort("Hallo", 0.5, 1.0)])
    # Datei misst 12,5 s, Twitch behauptet 14 s: kein Fenster darf ueber 12,5 s hinausgehen.
    monkeypatch.setattr(ranking, "dateidauer", lambda pfad: 12.5)
    a = [{"clip": f"c{i}", "kurztitel": f"Neu {i}"} for i in (5, 4, 3, 2, 1)]
    teile = teile_bauen(a, ranking_dict(), tmp_path / "arbeit")
    assert all(t.ende <= 12.5 + 1e-6 for t in teile)
    assert sum(t.ende - t.start for t in teile) >= 61.5 - 1e-6


def test_gesamt_einpassen_zielt_auf_mindestens_61_5():
    f = ranking._gesamt_einpassen([(0.0, 12.0)] * 5, [14.0] * 5)
    assert sum(e - s for s, e in f) >= 61.5 - 1e-6


def _fertig_mit_fehler():
    z = zustand("fertig")
    z.clips["r-r1"] = {"status": "fehler", "art": "ranking", "asset_url": "https://x/r-r1.mp4"}
    return z


def test_fertig_mit_fehlgeschlagener_meldung_sendet_erneut(tmp_path):
    s = Spuren()
    z = s.lauf(_fertig_mit_fehler(), tmp_path, a=[])
    assert z.clips["r-r1"]["status"] == "gemeldet"
    assert len(s.meldungen) == 1 and s.meldungen[0][0] == "Ranking fertig: Top 5 Trymacs Rage Momente"
    assert s.render_aufrufe == 0 and s.uploads == [] and s.hinweise == []
    assert z.rankings["r1"]["status"] == "fertig"


def test_erneute_meldung_scheitert_bleibt_fehler(tmp_path):
    s = Spuren()

    def kaputt(titel, text):
        raise RuntimeError("ntfy")

    s.melden = kaputt
    z = s.lauf(_fertig_mit_fehler(), tmp_path, a=[])
    assert z.clips["r-r1"]["status"] == "fehler"
    assert len(s.hinweise) == 1 and s.render_aufrufe == 0


def test_fertig_ohne_fehlerclip_bleibt_schon_fertig(tmp_path):
    for clips in ({}, {"r-r1": {"status": "gemeldet", "asset_url": "https://x/r-r1.mp4"}},
                  {"r-r1": {"status": "fehler"}}):
        s = Spuren()
        z = zustand("fertig")
        z.clips.update(clips)
        z = s.lauf(z, tmp_path, a=[])
        assert s.meldungen == [] and s.render_aufrufe == 0
        assert len(s.hinweise) == 1 and "schon fertig" in s.hinweise[0][0]


def test_auswahl_lesen_leer_nur_bei_fertig():
    assert auswahl_lesen("[]", ranking_dict("fertig")) == []
    for status in ("vorgeschlagen", "rendern", "fehler"):
        with pytest.raises(ValueError):
            auswahl_lesen("[]", ranking_dict(status))
    with pytest.raises(ValueError):
        auswahl_lesen(json.dumps(auswahl()[:4]), ranking_dict("fertig"))
