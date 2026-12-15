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
    def __init__(self, eintraege=None, bewertung=None, analyse_fehler=None):
        self.eintraege = eintraege or {}
        self.zerlegt = []
        self.analysiert = []
        self.gemeldet = []
        self.hinweise = []
        self.bewertet = []
        self.bewertung = bewertung
        self.analyse_fehler = analyse_fehler

    def zerlegen(self, video_id, login, ordner, jetzt):
        self.zerlegt.append(video_id)
        return self.eintraege[video_id]

    def analysieren(self, seg, video_id):
        self.analysiert.append(seg["id"])
        if self.analyse_fehler and seg["id"] in self.analyse_fehler:
            raise RuntimeError("Upload ins Release fehlgeschlagen")
        return {"layout": {"art": "breit", "gesichter": [], "spannen": []},
                "thumbnail_url": "t", "asset_url": "a"}

    def bewerten(self, clips):
        self.bewertet.append([c["id"] for c in clips])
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
