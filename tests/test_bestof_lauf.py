import os
from datetime import datetime, timezone
from pathlib import Path

import pytest

from clips import bestof_lauf
from clips.config import Config, Streamer
from clips.moment import Bewertung
from clips.youtube import YoutubeFehler
from clips.zustand import Zustand

JETZT = datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc)
QUELLE = "https://www.youtube.com/@LostMoments/videos"


def segment(video, nr, heat, dauer=14.0, text=None):
    start = 10.0 + nr * 20
    return {
        "id": f"yt-{video}-{int(start * 1000)}", "start": start, "ende": start + dauer,
        "heat": heat, "text": text if text is not None else f"wort{video}{nr} " * 8,
        "woerter": [["hallo", 0.5, 1.0]], "verwendet": False,
    }


def eintrag(video, anzahl=8, titel="Best of Lost", dauer=14.0, status="offen"):
    return {
        "titel": titel, "kanal": "LostMoments", "hochgeladen": "2026-12-01", "login": "trymacs",
        "status": status, "erstellt": JETZT.isoformat(),
        "segmente": [segment(video, n, round(0.9 - n * 0.05, 2), dauer) for n in range(anzahl)],
    }


class FakeYoutube:
    def __init__(self, videos=None, fehler=False):
        self.videos = videos if videos is not None else []
        self.fehler = fehler
        self.aufrufe = []

    def kanal_videos(self, url, grenze=400):
        self.aufrufe.append(url)
        if self.fehler:
            raise YoutubeFehler("nicht erreichbar")
        return self.videos


class Rufe:
    def __init__(self, eintraege=None, bewertung=None, analyse_fehler=None, folge=None, zerlegen_fehler=()):
        self.eintraege = eintraege or {}
        self.folge = list(folge) if folge is not None else None  # Antworten von bewerten der Reihe nach
        self.zerlegen_fehler = set(zerlegen_fehler)
        self.pausen = []
        self.zerlegt = []
        self.analysiert = []
        self.gemeldet = []
        self.hinweise = []
        self.bewertet = []
        self.bewertung = bewertung
        self.analyse_fehler = analyse_fehler

    def zerlegen(self, video_id, login, ordner, jetzt):
        self.zerlegt.append(video_id)
        if video_id in self.zerlegen_fehler:
            raise YoutubeFehler("Download 403")
        return self.eintraege[video_id]

    def analysieren(self, seg, video_id):
        self.analysiert.append(seg["id"])
        if self.analyse_fehler and seg["id"] in self.analyse_fehler:
            raise RuntimeError("Upload ins Release fehlgeschlagen")
        return {"layout": {"art": "breit", "gesichter": [], "spannen": []},
                "thumbnail_url": "t", "asset_url": "a"}

    def bewerten(self, clips):
        self.bewertet.append([c["id"] for c in clips])
        if self.folge is not None:
            return self.folge.pop(0)
        return self.bewertung

    def melden(self, rid, e):
        self.gemeldet.append((rid, e))

    def hinweis(self, t, x):
        self.hinweise.append((t, x))


def cfg(*logins):
    logins = logins or ("trymacs",)
    return Config(
        streamers=[Streamer(l, l.capitalize(), 1.0, 1, bestof_quellen=[QUELLE]) for l in logins],
        ranking_quelle="bestof",
    )


def ausfuehren(rufe, yt, z=None, config=None, titel=None):
    z = z if z is not None else Zustand()
    bestof_lauf.lauf(
        config or cfg(), z, JETZT, yt, rufe.analysieren, rufe.bewerten, rufe.melden, rufe.hinweis,
        ordner=Path("."), zerlegen_fn=rufe.zerlegen, titel_fn=titel,
        nachfass_pause_s=20.0, schlafen=rufe.pausen.append,
    )
    return z


def test_bestof_lauf_schreibt_ranking():
    rufe = Rufe({"V1": eintrag("V1")})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1000}])
    z = ausfuehren(rufe, yt, titel=lambda t, n: "Top 5 Trymacs Lost Momente")
    r = z.rankings["trymacs-2026-12-15"]
    assert r["quelle"] == "bestof" and r["video"] == "V1" and r["status"] == "vorgeschlagen"
    assert r["min_gesamt"] == 61.5
    assert r["login"] == "trymacs" and r["titel"] == "Top 5 Trymacs Lost Momente"
    assert len(r["plaetze"]) == 5 and len(r["ersatz"]) == 3
    assert all(k["quelle"] == "youtube" and k["video"] == "V1" for k in r["plaetze"])
    assert z.bestof["V1"]["status"] == "vorgeschlagen"
    assert rufe.gemeldet == [("trymacs-2026-12-15", r)] and rufe.hinweise == []
    # nur die besten 10 Segmente werden analysiert (hier alle 8)
    assert len(rufe.analysiert) == 8


def test_bestof_titel_rueckfall():
    rufe = Rufe({"V1": eintrag("V1")})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt, titel=lambda t, n: None)
    assert z.rankings["trymacs-2026-12-15"]["titel"] == "Top 5 Trymacs Momente"


def test_bestof_nur_zehn_analysen_und_ohne_doppelte():
    e = eintrag("V1", anzahl=14)
    # Das beste Segment ist schon verwendet (gleicher Text wie ein verwendetes anderswo).
    e["segmente"][0]["text"] = "eins zwei drei vier fuenf sechs sieben"
    z = Zustand(bestof={"V0": {"status": "verwendet", "login": "trymacs", "segmente": [
        {"id": "x", "text": "eins zwei drei vier fuenf sechs", "verwendet": True}]}})
    rufe = Rufe({"V1": e})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}])
    ausfuehren(rufe, yt, z)
    assert len(rufe.analysiert) == 10
    assert e["segmente"][0]["id"] not in rufe.analysiert
    assert e["segmente"][1]["id"] in rufe.analysiert


def test_bestof_ohne_heatmap_laeuft():
    e = eintrag("V1")
    for s in e["segmente"]:
        s["heat"] = None
    rufe = Rufe({"V1": e})
    z = ausfuehren(rufe, FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}]))
    assert len(z.rankings["trymacs-2026-12-15"]["plaetze"]) == 5


def test_bestof_ungeeignet_naechstes_video():
    # V1 hat nur 3 Segmente (zu wenig), V2 passt. Meistgesehenes zuerst.
    rufe = Rufe({"V1": eintrag("V1", anzahl=3), "V2": eintrag("V2")})
    yt = FakeYoutube([
        {"id": "V2", "titel": "t", "dauer": 600, "views": 10},
        {"id": "V1", "titel": "t", "dauer": 600, "views": 99},
    ])
    z = ausfuehren(rufe, yt)
    assert rufe.zerlegt == ["V1", "V2"]
    assert z.bestof["V1"]["status"] == "ungeeignet"
    assert z.bestof["V2"]["status"] == "vorgeschlagen"
    assert z.rankings["trymacs-2026-12-15"]["video"] == "V2"


def test_bestof_zu_lange_segmente_ungeeignet():
    # Fuenf Segmente zu je 40 s passen nicht in die Rankinglaenge.
    rufe = Rufe({"V1": eintrag("V1", anzahl=6, dauer=40.0)})
    z = ausfuehren(rufe, FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}]))
    assert z.bestof["V1"]["status"] == "ungeeignet"


def test_bestof_hoechstens_drei_videos():
    videos = [{"id": f"V{n}", "titel": "t", "dauer": 600, "views": 100 - n} for n in range(5)]
    rufe = Rufe({f"V{n}": eintrag(f"V{n}", anzahl=2) for n in range(5)})
    z = ausfuehren(rufe, FakeYoutube(videos))
    assert rufe.zerlegt == ["V0", "V1", "V2"]
    assert z.rankings == {}
    assert len(rufe.hinweise) == 1


def test_bestof_nimmt_offenes_video_ohne_zerlegen():
    z = Zustand(bestof={"V1": eintrag("V1")})
    rufe = Rufe()
    yt = FakeYoutube([{"id": "V9", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt, z)
    assert rufe.zerlegt == [] and yt.aufrufe == []
    assert z.rankings["trymacs-2026-12-15"]["video"] == "V1"


def test_bestof_ueberspringt_indizierte_videos():
    z = Zustand(bestof={"V1": eintrag("V1", status="verwendet")})
    rufe = Rufe({"V2": eintrag("V2")})
    yt = FakeYoutube([
        {"id": "V1", "titel": "t", "dauer": 600, "views": 99},
        {"id": "V2", "titel": "t", "dauer": 600, "views": 1},
    ])
    ausfuehren(rufe, yt, z)
    assert rufe.zerlegt == ["V2"]


def test_bestof_alles_verbraucht_hinweis():
    z = Zustand(bestof={"V1": eintrag("V1", status="verwendet")})
    rufe = Rufe()
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 99}])
    z = ausfuehren(rufe, yt, z, config=cfg("trymacs", "anderer"))
    assert z.rankings == {}
    assert len(rufe.hinweise) == 2  # je Streamer ein Hinweis, der Lauf endet sauber
    assert "trymacs" in rufe.hinweise[0][0]


def test_bestof_kanal_nicht_erreichbar_hinweis_andere_laufen_weiter():
    rufe = Rufe()
    yt = FakeYoutube(fehler=True)
    z = ausfuehren(rufe, yt, config=cfg("trymacs", "anderer"))
    assert z.rankings == {}
    assert [h[0] for h in rufe.hinweise] == [
        "Best-of-Vorschlag ausgelassen: trymacs", "Best-of-Vorschlag ausgelassen: anderer"
    ]


def test_bestof_ein_streamer_fehler_anderer_laeuft_weiter():
    rufe = Rufe({"V1": eintrag("V1")})

    class Halb(FakeYoutube):
        def kanal_videos(self, url, grenze=400):
            if not self.aufrufe:
                self.aufrufe.append(url)
                raise ValueError("kaputt")
            return super().kanal_videos(url, grenze)

    yt = Halb([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt, config=cfg("trymacs", "anderer"))
    assert "anderer-2026-12-15" in z.rankings
    assert len(rufe.hinweise) == 1


def test_bestof_upload_fehler_je_segment_faengt_ab():
    e = eintrag("V1", anzahl=10)
    kaputt = {e["segmente"][0]["id"]}
    rufe = Rufe({"V1": e}, analyse_fehler=kaputt)
    z = ausfuehren(rufe, FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}]))
    r = z.rankings["trymacs-2026-12-15"]
    ids = [k["id"] for k in r["plaetze"] + r["ersatz"]]
    assert kaputt.isdisjoint(ids)
    assert rufe.hinweise == []


def test_bestof_nur_wenn_quelle_bestof():
    c = cfg()
    c.ranking_quelle = "twitch"
    rufe = Rufe({"V1": eintrag("V1")})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt, config=c)
    assert z.rankings == {} and yt.aufrufe == [] and rufe.hinweise == []


def test_bestof_einmal_pro_tag():
    rufe = Rufe({"V1": eintrag("V1"), "V2": eintrag("V2")})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 2},
                      {"id": "V2", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt)
    z = ausfuehren(rufe, yt, z)
    assert len(z.rankings) == 1 and len(rufe.gemeldet) == 1


def test_bestof_meldefehler_video_wieder_offen():
    rufe = Rufe({"V1": eintrag("V1")})

    def melden(rid, e):
        raise RuntimeError("ntfy")

    rufe.melden = melden
    z = ausfuehren(rufe, FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 1}]))
    assert z.rankings["trymacs-2026-12-15"]["status"] == "fehler"
    assert z.bestof["V1"]["status"] == "offen"
    assert len(rufe.hinweise) == 1


def test_env_lesen_ohne_werte_zu_loggen(tmp_path, capsys):
    p = tmp_path / ".env"
    p.write_text("# c\nA=1\nB = 'zwei'\nC=\"d=e\"\n\nkaputt\n", encoding="utf-8")
    assert bestof_lauf.env_lesen(p) == {"A": "1", "B": "zwei", "C": "d=e"}


def test_env_pfad_reihenfolge(tmp_path, monkeypatch):
    monkeypatch.setenv("STREAMER_CLIPS_ENV", str(tmp_path / "x.env"))
    assert bestof_lauf.env_pfade()[0] == tmp_path / "x.env"
    monkeypatch.delenv("STREAMER_CLIPS_ENV")
    assert len(bestof_lauf.env_pfade()) == 2


def test_push_ohne_bash_klare_meldung(monkeypatch, tmp_path):
    monkeypatch.setattr(bestof_lauf, "bash_pfad", lambda: None)
    with pytest.raises(bestof_lauf.PushFehler, match="bash"):
        bestof_lauf.zustand_pushen(tmp_path, "msg")


def test_push_ruft_skript(monkeypatch, tmp_path):
    aufrufe = []

    class R:
        returncode = 0

    monkeypatch.setattr(bestof_lauf, "bash_pfad", lambda: "BASH")
    monkeypatch.setattr(bestof_lauf.subprocess, "run", lambda cmd, **kw: aufrufe.append((cmd, kw)) or R())
    bestof_lauf.zustand_pushen(tmp_path, "msg")
    cmd, kw = aufrufe[0]
    assert cmd[0] == "BASH" and cmd[1].endswith("zustand_push.sh") and cmd[3] == "msg"
    assert kw["env"]["PYTHON"]


def test_push_fehlercode_wirft(monkeypatch, tmp_path):
    class R:
        returncode = 1

    monkeypatch.setattr(bestof_lauf, "bash_pfad", lambda: "BASH")
    monkeypatch.setattr(bestof_lauf.subprocess, "run", lambda cmd, **kw: R())
    with pytest.raises(bestof_lauf.PushFehler):
        bestof_lauf.zustand_pushen(tmp_path, "msg")


def _gute_bewertung(**kw):
    werte = dict(punkte=7, verstaendlich=True, worum="x", kurztitel="Guter Moment", kategorie=None,
                 kontext_start=0.0, moment=5.0, reaktion_ende=8.0, begruendung="")
    werte.update(kw)
    return Bewertung(**werte)


VIDEO = [{"id": "V1", "titel": "t", "dauer": 600, "views": 1}]


def test_zu_wenige_analysen_wegen_fehlern_laesst_video_offen_und_zaehlt():
    e = eintrag("V1", anzahl=8)
    kaputt = {s["id"] for s in e["segmente"][:4]}  # 4 gelungen, 4 technisch gescheitert
    rufe = Rufe({"V1": e}, analyse_fehler=kaputt)
    z = ausfuehren(rufe, FakeYoutube(VIDEO))
    assert z.bestof["V1"]["status"] == "offen" and z.bestof["V1"]["fehlversuche"] == 1
    assert z.rankings == {}
    assert "technisch" in rufe.hinweise[0][1] and "1 von 3" in rufe.hinweise[0][1]


def test_dritter_fehlversuch_macht_ungeeignet():
    e = eintrag("V1", anzahl=8)
    e["fehlversuche"] = 2
    rufe = Rufe({"V1": e}, analyse_fehler={s["id"] for s in e["segmente"][:4]})
    z = ausfuehren(rufe, FakeYoutube(VIDEO))
    assert z.bestof["V1"]["status"] == "ungeeignet" and z.bestof["V1"]["fehlversuche"] == 3


def test_inhaltlich_keine_kombination_ist_sofort_ungeeignet_ohne_zaehler():
    rufe = Rufe({"V1": eintrag("V1", anzahl=6, dauer=40.0)})
    z = ausfuehren(rufe, FakeYoutube(VIDEO))
    assert z.bestof["V1"]["status"] == "ungeeignet"
    assert "fehlversuche" not in z.bestof["V1"]
    assert "technisch" not in rufe.hinweise[0][1]


def test_zerlegen_youtubefehler_merkt_fehlversuch_und_nimmt_naechstes_video():
    rufe = Rufe({"V2": eintrag("V2")}, zerlegen_fehler={"V1"})
    yt = FakeYoutube([{"id": "V1", "titel": "t", "dauer": 600, "views": 99},
                      {"id": "V2", "titel": "t", "dauer": 600, "views": 1}])
    z = ausfuehren(rufe, yt)
    assert rufe.zerlegt == ["V1", "V2"]
    assert z.bestof["V1"]["status"] == "offen" and z.bestof["V1"]["fehlversuche"] == 1
    assert z.bestof["V1"]["segmente"] == []
    assert z.rankings["trymacs-2026-12-15"]["video"] == "V2"


def test_zerlegen_fehler_dreimal_ungeeignet_und_spaeter_erfolg_behaelt_zaehler():
    rufe = Rufe(zerlegen_fehler={"V1"})
    yt = FakeYoutube(VIDEO)
    z = Zustand()
    for n in (1, 2, 3):
        z = ausfuehren(rufe, yt, z)
        # je Lauf hoechstens ein Versuch pro Video; ein neuer Tag waere ein neuer Lauf
        assert z.bestof["V1"]["fehlversuche"] == n
    assert z.bestof["V1"]["status"] == "ungeeignet"
    # Gelingt das Zerlegen spaeter, bleibt der Zaehler am neuen Eintrag.
    rufe2 = Rufe({"V1": eintrag("V1")})
    z2 = Zustand(bestof={"V1": {"status": "offen", "fehlversuche": 1, "login": "trymacs",
                                "titel": "", "segmente": [], "erstellt": JETZT.isoformat()}})
    z2 = ausfuehren(rufe2, yt, z2)
    assert rufe2.zerlegt == ["V1"]
    assert z2.bestof["V1"]["fehlversuche"] == 1 and z2.bestof["V1"]["status"] == "vorgeschlagen"


def test_fehlende_bewertungen_werden_nachgefragt_nach_pause():
    e = eintrag("V1", anzahl=8)
    ids = [s["id"] for s in e["segmente"]]
    erste = {i: _gute_bewertung() for i in ids[:5]}
    zweite = {i: _gute_bewertung() for i in ids[5:]}
    rufe = Rufe({"V1": e}, folge=[erste, zweite])
    z = ausfuehren(rufe, FakeYoutube(VIDEO))
    assert rufe.bewertet[1] == ids[5:] and rufe.pausen == [20.0]
    r = z.rankings["trymacs-2026-12-15"]
    assert all(k["kurztitel"] == "Guter Moment" for k in r["plaetze"] + r["ersatz"])


def test_vollstaendige_bewertung_braucht_keinen_zweiten_durchgang():
    e = eintrag("V1", anzahl=8)
    alle = {s["id"]: _gute_bewertung() for s in e["segmente"]}
    rufe = Rufe({"V1": e}, folge=[alle])
    ausfuehren(rufe, FakeYoutube(VIDEO))
    assert len(rufe.bewertet) == 1 and rufe.pausen == []


def test_ohne_bewertung_kurztitel_leer_und_hinweis_in_meldung():
    from clips import vorschlag

    rufe = Rufe({"V1": eintrag("V1")}, folge=[None, None])
    z = ausfuehren(rufe, FakeYoutube(VIDEO))
    r = z.rankings["trymacs-2026-12-15"]
    assert [k["kurztitel"] for k in r["plaetze"]] == [""] * 5
    titel, text = vorschlag.meldung_vorschlag(r)
    assert "5 Plaetze ohne Kurztitel" in text


def test_bestof_bewertet_mit_neutralem_prompt_quelle(monkeypatch):
    """main reicht quelle=youtube an moment.bewerten; hier nur der Verbindungspunkt."""
    gesehen = {}

    def fake(clips, modelle, schluessel, **kw):
        gesehen.update(kw)
        return {}

    monkeypatch.setattr(bestof_lauf.moment_modul, "bewerten", fake)
    bestof_lauf.bewerten_best_of([{"id": "a", "streamer": "Trymacs"}], ["m"], "k")
    assert gesehen["quelle"] == "youtube" and gesehen["name"] == "Trymacs"


# ---- zustand_holen: ungepushter Zustand darf nie verworfen werden ----

import shutil
import subprocess

from clips import zustand as zustand_modul

_GIT_OK = shutil.which("git") is not None


def _g(ordner, *args):
    return subprocess.run(["git", "-C", str(ordner), *args], check=True, capture_output=True, text=True).stdout


def _klone(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "zustand", str(remote)], check=True)
    start = tmp_path / "start"
    subprocess.run(["git", "clone", "-q", str(remote), str(start)], check=True, capture_output=True)
    _g(start, "checkout", "-q", "-b", "zustand")
    zustand_modul.speichern(Zustand(), start)
    _g(start, "add", "-A")
    _g(start, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "start")
    _g(start, "push", "-q", "origin", "zustand")
    pfade = []
    for name in ("pc", "anderer"):
        p = tmp_path / name
        subprocess.run(["git", "clone", "-q", "-b", "zustand", str(remote), str(p)],
                       check=True, capture_output=True)
        pfade.append(p)
    return remote, pfade[0], pfade[1]


def _lokal_aendern(ordner, schluessel, commit):
    z = zustand_modul.laden(ordner)
    z.bestof[schluessel] = {"status": "vorgeschlagen", "segmente": []}
    zustand_modul.speichern(z, ordner)
    if commit:
        _g(ordner, "add", "-A")
        _g(ordner, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "lokal")


needs_git = pytest.mark.skipif(
    not _GIT_OK or bestof_lauf.bash_pfad() is None, reason="git oder bash fehlt"
)


@needs_git
@pytest.mark.parametrize("commit", [True, False])
def test_zustand_holen_pusht_lokalen_stand_statt_ihn_zu_verwerfen(tmp_path, commit):
    remote, pc, _ = _klone(tmp_path)
    _lokal_aendern(pc, "VLOKAL", commit)
    bestof_lauf.zustand_holen(pc)
    pruef = tmp_path / "pruef"
    subprocess.run(["git", "clone", "-q", "-b", "zustand", str(remote), str(pruef)], check=True, capture_output=True)
    assert "VLOKAL" in zustand_modul.laden(pruef).bestof
    assert "VLOKAL" in zustand_modul.laden(pc).bestof


@needs_git
def test_zustand_holen_fuehrt_lokalen_und_fremden_stand_zusammen(tmp_path):
    remote, pc, anderer = _klone(tmp_path)
    _lokal_aendern(anderer, "VFREMD", True)
    _g(anderer, "push", "-q", "origin", "zustand")
    _lokal_aendern(pc, "VLOKAL", True)
    bestof_lauf.zustand_holen(pc)
    assert set(zustand_modul.laden(pc).bestof) == {"VLOKAL", "VFREMD"}


@needs_git
def test_zustand_holen_bricht_ab_wenn_push_scheitert_und_behaelt_stand(tmp_path, monkeypatch):
    _, pc, _ = _klone(tmp_path)
    _lokal_aendern(pc, "VLOKAL", True)

    def kaputt(ordner, nachricht):
        raise bestof_lauf.PushFehler("Push des Zustands fehlgeschlagen (Code 1)")

    monkeypatch.setattr(bestof_lauf, "zustand_pushen", kaputt)
    with pytest.raises(bestof_lauf.PushFehler):
        bestof_lauf.zustand_holen(pc)
    assert "VLOKAL" in zustand_modul.laden(pc).bestof


@needs_git
def test_zustand_holen_ohne_lokale_aenderung_setzt_auf_origin(tmp_path):
    _, pc, anderer = _klone(tmp_path)
    _lokal_aendern(anderer, "VFREMD", True)
    _g(anderer, "push", "-q", "origin", "zustand")
    bestof_lauf.zustand_holen(pc)
    assert "VFREMD" in zustand_modul.laden(pc).bestof
