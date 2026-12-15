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
        "kontext_start": 2.0, "moment": 6.0, "reaktion_ende": 10.0, "punkte": 8,
        "layout": {"art": "breit", "gesichter": [], "spannen": []},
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

    def laden(clip, ordner):
        ziel = Path(ordner) / f"{clip.id}-roh.mp4"
        subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30", "-f", "lavfi",
             "-i", "sine", "-t", "13", "-pix_fmt", "yuv420p", str(ziel)],
            check=True, capture_output=True,
        )
        return ziel

    monkeypatch.setattr(bauen_modul, "laden", laden)
    monkeypatch.setattr(ranking, "einblenden", lambda: True)
    monkeypatch.setattr(
        ranking, "transkribieren", lambda pfad: [Wort("Hallo", 0.5, 1.0), Wort("Welt", 5.0, 5.5)]
    )
    r = ranking_dict()
    r["plaetze"] = [
        kandidat(i, layout={"art": "eine", "gesichter": [[200, 80, 60, 60]], "spannen": [[60, 160]]})
        if i == 1 else kandidat(i)
        for i in range(1, 6)
    ]
    a = [{"clip": f"c{i}", "kurztitel": f"Neu {i}"} for i in (5, 4, 3, 2, 1)]
    teile = teile_bauen(a, r, tmp_path / "arbeit")
    assert [t.platz for t in teile] == [5, 4, 3, 2, 1]
    assert [t.kurztitel for t in teile] == [f"Neu {i}" for i in (5, 4, 3, 2, 1)]
    assert all(4.0 <= t.ende - t.start <= 25.0 for t in teile)
    assert 61.0 <= sum(t.ende - t.start for t in teile) <= 90.0
    assert teile[4].art == "eine" and len(teile[4].ausschnitte) == 1
    assert teile[0].art == "breit" and teile[0].ausschnitte == []
    assert teile[0].woerter[1].start == 5.0  # absolute Zeiten
    ziel = tmp_path / "r.mp4"
    dauer = rendern_ranking(teile, "Top 5 Test Momente", ziel, ffmpeg)
    assert ziel.exists() and 61.0 <= dauer <= 90.0
    assert dauer == pytest.approx(dateidauer(ziel))


def _stub_laden(monkeypatch, echte_dauer=30.0, wort_aufrufe=None):
    """Laden und Dateidauer gestubbt; Lautheit darf nie gebraucht werden."""
    monkeypatch.setattr(bauen_modul, "laden", lambda clip, ordner: Path(ordner) / f"{clip.id}.mp4")
    monkeypatch.setattr(ranking, "dateidauer", lambda pfad: echte_dauer)
    monkeypatch.setattr(ranking, "_aufloesung", lambda pfad: (1920, 1080))

    def transkript(pfad):
        if wort_aufrufe is not None:
            wort_aufrufe.append(pfad)
        return []

    monkeypatch.setattr(ranking, "transkribieren", transkript)
    monkeypatch.setattr(ranking, "einblenden", lambda: False)

    def verboten(*a, **k):
        raise AssertionError("Lautheit darf nicht berechnet werden")

    monkeypatch.setattr("clips.kern.lautheit", verboten)


def _auswahl_alle():
    return [{"clip": f"c{i}", "kurztitel": f"Neu {i}"} for i in (5, 4, 3, 2, 1)]


def test_teile_bauen_nimmt_gespeicherte_fenster_und_rechnet_nicht_neu(tmp_path, monkeypatch):
    aufrufe = []
    _stub_laden(monkeypatch, 30.0, aufrufe)
    r = ranking_dict()
    # Summe der Grundfenster 70 s: liegt im Zielbereich, bleibt unveraendert
    r["plaetze"] = [kandidat(i, dauer=30.0, start=2.0, ende=16.0) for i in range(1, 6)]
    teile = teile_bauen(_auswahl_alle(), r, tmp_path)
    assert [(t.start, t.ende) for t in teile] == [(2.0, 16.0)] * 5
    assert aufrufe == []  # Untertitel aus: kein Transkript


def test_teile_bauen_transkribiert_nur_mit_untertiteln(tmp_path, monkeypatch):
    aufrufe = []
    _stub_laden(monkeypatch, 30.0, aufrufe)
    monkeypatch.setattr(ranking, "einblenden", lambda: True)
    r = ranking_dict()
    r["plaetze"] = [kandidat(i, dauer=30.0, start=2.0, ende=16.0) for i in range(1, 6)]
    teile_bauen(_auswahl_alle(), r, tmp_path)
    assert len(aufrufe) == 5


def test_teile_bauen_nach_tausch_passt_neu_ein(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    r = ranking_dict()
    # Summe 58 s, Spielraum vorn (start > 0): wird auf 61,5 bis 89,8 verlaengert
    r["plaetze"] = [
        kandidat(i, dauer=30.0, start=6.0, ende=17.6, kontext_start=7.0, reaktion_ende=16.0)
        for i in range(1, 6)
    ]
    teile = teile_bauen(_auswahl_alle(), r, tmp_path)
    gesamt = sum(t.ende - t.start for t in teile)
    assert 61.5 - 1e-6 <= gesamt <= 89.8 + 1e-6


def test_teile_bauen_datei_kuerzer_als_dauer(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 18.0)
    r = ranking_dict()
    r["plaetze"] = [
        kandidat(i, dauer=30.0, start=2.0, ende=14.0, kontext_start=3.0, reaktion_ende=13.0)
        for i in range(1, 6)
    ]
    teile = teile_bauen(_auswahl_alle(), r, tmp_path)
    assert all(t.ende <= 18.0 + 1e-6 for t in teile)
    assert sum(t.ende - t.start for t in teile) >= 61.5 - 1e-6


def test_teile_bauen_alter_eintrag_ohne_felder_wirft_auswahl_passt_nicht(tmp_path, monkeypatch):
    _stub_laden(monkeypatch)
    r = ranking_dict()
    alt = {"id": "c3", "titel": "Alt", "views": 1, "thumbnail_url": "", "dauer": 14.0,
           "kurztitel": "Alt", "kategorie": "rage", "start": 0.0, "ende": 12.0,
           "spitzen": [3.0], "gesicht": [1, 2, 3, 4]}
    r["plaetze"] = [alt if k["id"] == "c3" else k for k in r["plaetze"]]
    with pytest.raises(ranking.AuswahlPasstNicht):
        teile_bauen(_auswahl_alle(), r, tmp_path)


def test_teile_bauen_passt_nicht_wirft_auswahl_passt_nicht(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    r = ranking_dict()
    # Grundfenster je 4 s (20 s gesamt), Clips 14 s lang: 61,5 s unerreichbar
    r["plaetze"] = [
        kandidat(i, dauer=14.0, start=0.0, ende=4.0, kontext_start=0.0, reaktion_ende=3.0)
        for i in range(1, 6)
    ]
    with pytest.raises(ranking.AuswahlPasstNicht):
        teile_bauen(_auswahl_alle(), r, tmp_path)


def test_lauf_auswahl_passt_nicht_hinweis_und_bleibt_vorgeschlagen(tmp_path):
    s = Spuren(bauen_fehler=ranking.AuswahlPasstNicht("x"))
    z = zustand()
    vorher = [k["id"] for k in z.rankings["r1"]["plaetze"]]
    s.lauf(z, tmp_path)
    r = z.rankings["r1"]
    assert r["status"] == "vorgeschlagen"
    assert [k["id"] for k in r["plaetze"]] == vorher
    assert s.render_aufrufe == 0
    assert s.hinweise[-1][1] == "Auswahl passt nicht in 61 bis 90 s, anderen Ersatz wählen"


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
    ffmpeg = ffmpeg_pfad()
    if ffmpeg is None:
        pytest.skip("kein ffmpeg")
    quelle = _testvideo(ffmpeg, tmp_path / "q.mp4", 13)
    # Sollzeit 0 bis 20 s je Teil, die Quelle hat nur 13 s: Summe der Sollzeiten waere 100 s.
    teile = [Teil(platz=p, quelle=quelle, start=0.0, ende=20.0, kurztitel=f"T{p}", art="breit", ausschnitte=[], woerter=[])
             for p in range(5, 0, -1)]
    ziel = tmp_path / "r.mp4"
    dauer = rendern_ranking(teile, "Top 5 Test Momente", ziel, ffmpeg)
    assert dauer == pytest.approx(dateidauer(ziel))
    assert 60.0 <= dauer <= 70.0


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


def test_verworfenes_ranking_wird_abgewiesen(tmp_path):
    s = Spuren()
    z = zustand("verworfen")
    vorher = json.dumps(z.rankings["r1"], sort_keys=True)
    z = s.lauf(z, tmp_path)
    assert s.render_aufrufe == 0 and s.uploads == [] and s.meldungen == []
    assert len(s.hinweise) == 1 and "verworfen" in s.hinweise[0][0] + s.hinweise[0][1]
    assert z.rankings["r1"]["status"] == "verworfen"
    assert json.dumps(z.rankings["r1"], sort_keys=True) == vorher
    assert "r-r1" not in z.clips


def _bestof_ranking():
    r = ranking_dict()
    r["plaetze"] = [
        kandidat(i, id=f"yt-v1-{i}000", quelle="youtube", video="v1", offset=float(i), heat=0.5,
                 asset_url=f"https://x/yt-v1-{i}000.mp4", dauer=30.0, start=2.0, ende=16.0)
        for i in range(1, 6)
    ]
    r["ersatz"] = []
    return r


def _auswahl_bestof():
    return [{"clip": f"yt-v1-{i}000", "kurztitel": f"Neu {i}"} for i in (5, 4, 3, 2, 1)]


def test_bestof_platz_laedt_asset(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    geladen = []

    def fake(url, ziel, *a, **k):
        geladen.append(url)
        Path(ziel).write_bytes(b"x")

    monkeypatch.setattr(ranking, "_asset_laden", fake)
    monkeypatch.setattr(bauen_modul, "laden", lambda *a: (_ for _ in ()).throw(AssertionError("Twitch")))
    teile = teile_bauen(_auswahl_bestof(), _bestof_ranking(), tmp_path)
    assert sorted(geladen) == [f"https://x/yt-v1-{i}000.mp4" for i in range(1, 6)]
    assert [(t.start, t.ende) for t in teile] == [(2.0, 16.0)] * 5


def test_twitch_unveraendert(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    monkeypatch.setattr(ranking, "_asset_laden", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Asset")))
    r = ranking_dict()
    r["plaetze"] = [kandidat(i, dauer=30.0, start=2.0, ende=16.0) for i in range(1, 6)]
    assert len(teile_bauen(_auswahl_alle(), r, tmp_path)) == 5


class _Antwort:
    def __init__(self, code=200, bloecke=(b"ab",), fehler=None):
        self.status_code, self.bloecke, self.fehler = code, bloecke, fehler

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_content(self, chunk_size):
        for b in self.bloecke:
            yield b
        if self.fehler:
            raise self.fehler


class _Http:
    def __init__(self, antwort=None, fehler=None):
        self.antwort, self.fehler, self.aufruf = antwort, fehler, None

    def get(self, url, **kw):
        self.aufruf = (url, kw)
        if self.fehler:
            raise self.fehler
        return self.antwort


def test_asset_laden_schreibt_datei(tmp_path):
    http = _Http(_Antwort())
    ranking._asset_laden("https://x/a.mp4", tmp_path / "a.mp4", http)
    assert (tmp_path / "a.mp4").read_bytes() == b"ab"
    assert http.aufruf[1]["timeout"] == 60 and http.aufruf[1]["stream"] is True


@pytest.mark.parametrize("http", [
    _Http(_Antwort(code=404)),
    _Http(fehler=OSError("Authorization: Bearer geheim")),
    _Http(_Antwort(bloecke=(b"ab",), fehler=OSError("abgebrochen geheim"))),
])
def test_youtube_fehler_wird_downloadfehler(tmp_path, http):
    ziel = tmp_path / "a.mp4"
    with pytest.raises(bauen_modul.DownloadFehler) as e:
        ranking._asset_laden("https://x/a.mp4?token=geheim", ziel, http)
    assert "geheim" not in str(e.value)
    assert not ziel.exists()


def test_ladefehler_im_lauf_status_fehler_und_hinweis(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    monkeypatch.setattr(ranking, "_asset_laden", lambda *a, **k: (_ for _ in ()).throw(
        bauen_modul.DownloadFehler("Asset-Download fehlgeschlagen: HTTP 404")))
    z = Zustand(rankings={"r1": _bestof_ranking()})
    sp = Spuren()
    lauf("r1", _auswahl_bestof(), z, JETZT, lambda a, r: teile_bauen(a, r, tmp_path), sp.rendern,
         sp.hochladen, sp.melden, sp.hinweis, tmp_path)
    assert z.rankings["r1"]["status"] == "vorgeschlagen"
    assert sp.hinweise and "DownloadFehler" in sp.hinweise[0][1]
    assert sp.render_aufrufe == 0 and list(tmp_path.glob("*.mp4")) == []


def test_fertig_markiert_segmente_verwendet(tmp_path):
    z = Zustand(rankings={"r1": _bestof_ranking()}, bestof={"v1": {
        "status": "vorgeschlagen",
        "segmente": [{"id": f"yt-v1-{i}000", "verwendet": False} for i in range(1, 7)],
    }})
    Spuren().lauf(z, tmp_path, _auswahl_bestof())
    assert z.rankings["r1"]["status"] == "fertig"
    verw = {s["id"]: s["verwendet"] for s in z.bestof["v1"]["segmente"]}
    assert [verw[f"yt-v1-{i}000"] for i in range(1, 7)] == [True] * 5 + [False]
    assert z.bestof["v1"]["status"] == "verwendet"


def test_bestof_platz_nutzt_eigenen_lader(tmp_path, monkeypatch):
    """Die Probe reicht lokale Pfade ueber lader durch; der HTTP-Lader bleibt unberuehrt."""
    _stub_laden(monkeypatch, 30.0)
    monkeypatch.setattr(ranking, "_asset_laden", lambda *a, **k: (_ for _ in ()).throw(AssertionError("HTTP")))
    geladen = []

    def lader(url, ziel):
        geladen.append(url)
        Path(ziel).write_bytes(b"x")

    teile = teile_bauen(_auswahl_bestof(), _bestof_ranking(), tmp_path, lader=lader)
    assert sorted(geladen) == [f"https://x/yt-v1-{i}000.mp4" for i in range(1, 6)]
    assert len(teile) == 5


def _kurz_ranking(min_gesamt=None):
    r = _bestof_ranking()
    r["plaetze"] = [dict(k, dauer=8.0, start=0.0, ende=8.0, kontext_start=0.0, reaktion_ende=8.0)
                    for k in r["plaetze"]]
    if min_gesamt is not None:
        r["min_gesamt"] = min_gesamt
    return r


def _stub_asset(monkeypatch):
    monkeypatch.setattr(ranking, "_asset_laden", lambda url, ziel, *a, **k: Path(ziel).write_bytes(b"x"))


def test_teile_bauen_nutzt_min_gesamt(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 8.0)
    _stub_asset(monkeypatch)
    teile = teile_bauen(_auswahl_bestof(), _kurz_ranking(30.0), tmp_path)
    assert sum(t.ende - t.start for t in teile) == pytest.approx(40.0)
    with pytest.raises(ranking.AuswahlPasstNicht):
        teile_bauen(_auswahl_bestof(), _kurz_ranking(), tmp_path)


def test_lauf_dauerpruefung_kurz(tmp_path):
    z = zustand()
    z.rankings["r1"]["min_gesamt"] = 30.0
    z = Spuren(dauer=40.0).lauf(z, tmp_path)
    assert z.rankings["r1"]["status"] == "fertig"


def test_lauf_dauerpruefung_kurz_toleranz_und_untergrenze(tmp_path):
    for dauer, status in ((29.5, "fertig"), (29.0, "fehler")):
        z = zustand()
        z.rankings["r1"]["min_gesamt"] = 30.0
        assert Spuren(dauer=dauer).lauf(z, tmp_path).rankings["r1"]["status"] == status


def test_lauf_ohne_min_gesamt_bleibt_61(tmp_path):
    z = Spuren(dauer=40.0).lauf(zustand(), tmp_path)
    assert z.rankings["r1"]["status"] == "fehler"


def test_hinweis_passt_nicht_nennt_echte_untergrenze(tmp_path):
    s = Spuren(bauen_fehler=ranking.AuswahlPasstNicht("x"))
    z = Zustand(rankings={"r1": dict(ranking_dict(), min_gesamt=30.0)})
    s.lauf(z, tmp_path)
    assert s.hinweise[-1][1] == "Auswahl passt nicht in 30 bis 90 s, anderen Ersatz wählen"


def test_hinweis_dauer_ausserhalb_nennt_echte_untergrenze(tmp_path):
    s = Spuren(dauer=20.0)
    z = Zustand(rankings={"r1": dict(ranking_dict(), min_gesamt=30.0)})
    s.lauf(z, tmp_path)
    assert "ausserhalb von 30 bis 90 s" in s.hinweise[-1][1]


def test_auswahl_passt_nicht_meldung_nennt_untergrenze(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 8.0)
    _stub_asset(monkeypatch)
    r = _kurz_ranking(30.0)
    r["plaetze"] = [dict(k, dauer=2.0, start=0.0, ende=2.0, reaktion_ende=2.0) for k in r["plaetze"]]
    with pytest.raises(ranking.AuswahlPasstNicht, match="30 bis 90 s"):
        teile_bauen(_auswahl_bestof(), r, tmp_path)


def test_altes_ranking_mit_asset_im_release_clips_bleibt_ladbar(tmp_path, monkeypatch):
    """Rankings von vor dem Release `bestof` tragen ihre URL: der Tag ist egal, geladen wird die URL."""
    _stub_laden(monkeypatch, 30.0)
    geladen = []
    monkeypatch.setattr(ranking, "_asset_laden", lambda url, ziel, *a, **k: (geladen.append(url), Path(ziel).write_bytes(b"x")))
    r = _bestof_ranking()
    r["plaetze"] = [dict(k, asset_url=f"https://github.com/o/r/releases/download/clips/{k['id']}.mp4")
                    for k in r["plaetze"]]
    teile_bauen(_auswahl_bestof(), r, tmp_path)
    assert all("/download/clips/" in u for u in geladen) and len(geladen) == 5


def test_teile_bauen_kurzmodus_verlaengert_bis_zum_material(tmp_path, monkeypatch):
    _stub_laden(monkeypatch, 30.0)
    _stub_asset(monkeypatch)
    r = _kurz_ranking(30.0)
    r["plaetze"] = [dict(k, dauer=30.0, start=10.0, ende=15.0, kontext_start=10.0, reaktion_ende=15.0)
                    for k in r["plaetze"]]
    teile = teile_bauen(_auswahl_bestof(), r, tmp_path)
    assert sum(t.ende - t.start for t in teile) == pytest.approx(61.5, abs=1e-3)
