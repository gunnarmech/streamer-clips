from datetime import datetime, timedelta, timezone

from clips import vorschlag
from clips.config import Config, Streamer
from clips.modell import Clip
from clips.vorschlag import FORMATE, auswaehlen, formattitel, naechstes_format, verbraucht
from clips.zustand import Zustand

JETZT = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)


def kand(nr, views, kategorie="rage", gesicht=None, spitzen=(), dauer=30.0, start=0.0, ende=12.0):
    return {
        "id": f"k{nr}", "titel": f"Titel {nr}", "views": views, "thumbnail_url": "",
        "dauer": dauer, "kurztitel": f"Kurz {nr}", "kategorie": kategorie,
        "start": start, "ende": ende, "spitzen": list(spitzen), "gesicht": gesicht,
    }


def clip(nr, views, created=None):
    return Clip(
        id=f"c{nr}", url="", broadcaster_login="trymacs", title=f"Clip {nr}",
        view_count=views, created_at=created or JETZT - timedelta(days=nr + 1),
        duration=30.0, video_id=None, vod_offset=None, thumbnail_url=f"t{nr}",
    )


class FakeTwitch:
    def __init__(self, liste):
        self.liste = liste

    def user_id(self, login):
        return "42"

    def clips(self, broadcaster_id, login, start, ende, limit=100):
        treffer = [c for c in self.liste if start <= c.created_at < ende]
        return sorted(treffer, key=lambda c: -c.view_count)[:limit]


class Rufe:
    def __init__(self):
        self.analysiert = []
        self.gemeldet = []
        self.hinweise = []

    def analysieren(self, c, ohne=()):
        self.analysiert.append(c.id)
        if c.id in ohne:
            return None
        return {"start": 0.0, "ende": 12.0, "spitzen": [], "gesicht": None,
                "dauer": c.duration, "text": ""}

    def einschaetzen(self, clips):
        return {c["id"]: {"kategorie": "rage", "kurztitel": f"K {c['id']}"} for c in clips}


def lauf(liste, z=None, now=JETZT, ohne=(), rufe=None):
    rufe = rufe or Rufe()
    z = z if z is not None else Zustand()
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])
    z = vorschlag.lauf(
        cfg, FakeTwitch(liste), z, now,
        lambda c: rufe.analysieren(c, ohne), rufe.einschaetzen,
        lambda i, e: rufe.gemeldet.append((i, e)),
        lambda t, x: rufe.hinweise.append((t, x)),
    )
    return z, rufe


def test_formattitel():
    assert formattitel("rage", "Trymacs", 1, None) == "Top 5 Trymacs Rage Momente"
    assert formattitel("rage", "Trymacs", 2, None) == "Top 5 Trymacs Rage Momente Teil 2"
    assert formattitel("momente", "Trymacs", 1, None) == "Top 5 Trymacs Momente"
    assert formattitel("lost", "Trymacs", 1, None) == "Top 5 Trymacs Lost Momente"
    assert formattitel("lachflash", "Trymacs", 1, None) == "Top 5 Trymacs Lachflash Momente"
    assert formattitel("fails", "Trymacs", 3, None) == "Top 5 Trymacs Fails Teil 3"
    assert formattitel("meistgesehen", "Trymacs", 3, 2023) == "Top 5 meistgesehene Trymacs Clips 2023"
    assert formattitel("vergessen", "Trymacs", 3, 2023) == "Top 5 vergessene Trymacs Clips 2023"


def test_auswahl_reihenfolge():
    kandidaten = [kand(i, 100 * (i + 1)) for i in range(7)]
    plaetze, ersatz = auswaehlen(kandidaten, "rage", None)
    assert [k["views"] for k in plaetze] == [300, 400, 500, 600, 700]
    assert [k["views"] for k in ersatz] == [200, 100]
    kandidaten += [kand(i, 10, kategorie="lost") for i in range(10, 14)]
    plaetze, ersatz = auswaehlen(kandidaten, "rage", None)
    assert all(k["kategorie"] == "rage" for k in plaetze + ersatz)


def test_auswahl_ersatz_hoechstens_drei():
    plaetze, ersatz = auswaehlen([kand(i, i + 1) for i in range(12)], "rage", None)
    assert len(plaetze) == 5 and len(ersatz) == 3


def test_auswahl_gesicht_pflicht():
    kandidaten = [kand(i, 1000 - i) for i in range(5)]
    kandidaten.append(kand(5, 10, gesicht=[1, 2, 3, 4], spitzen=[5.0]))
    plaetze, _ = auswaehlen(kandidaten, "rage", None)
    assert "k5" in [k["id"] for k in plaetze]
    assert len(plaetze) == 5
    assert [k["views"] for k in plaetze] == sorted(k["views"] for k in plaetze)


def test_auswahl_momente_bevorzugt_gesicht():
    kandidaten = [kand(i, 1000 - i, kategorie=None) for i in range(5)]
    kandidaten += [kand(5 + i, 10 + i, kategorie=None, gesicht=[1, 2, 3, 4]) for i in range(5)]
    plaetze, _ = auswaehlen(kandidaten, "momente", None)
    assert {k["id"] for k in plaetze} == {f"k{5 + i}" for i in range(5)}


def test_auswahl_jahr_und_zu_wenig():
    kandidaten = [kand(i, 100 + i, kategorie=None) for i in range(5)]
    for k in kandidaten[:2]:
        k["jahr"] = 2022
    for k in kandidaten[2:]:
        k["jahr"] = 2023
    assert auswaehlen(kandidaten, "meistgesehen", 2023) is None
    assert auswaehlen(kandidaten[:4], "rage", None) is None


def test_auswahl_laenge_unmoeglich():
    kurz = [kand(i, 100 + i, dauer=10.0) for i in range(5)]  # 5 x 10 s = 50 s < 61 s
    assert auswaehlen(kurz, "rage", None) is None


def test_verbraucht_raus():
    z = Zustand(rankings={
        "r1": {"login": "trymacs", "status": "fertig", "plaetze": [kand(0, 1)], "ersatz": [kand(1, 1)]},
        "r2": {"login": "trymacs", "status": "vorgeschlagen", "plaetze": [kand(2, 1)], "ersatz": []},
        "r3": {"login": "trymacs", "status": "rendern", "plaetze": [kand(3, 1)], "ersatz": []},
        "r4": {"login": "trymacs", "status": "fehler", "plaetze": [kand(4, 1)], "ersatz": []},
    })
    assert verbraucht(z) == {"k0", "k1", "k3"}

    clips = [clip(i, 1000 - i) for i in range(6)]
    alt = "2026-12-01T14:00:00+00:00"
    fertig = Zustand(rankings={"r1": {
        "login": "trymacs", "status": "fertig", "erstellt": alt, "format": "rage", "jahr": None,
        "plaetze": [{"id": "c0"}], "ersatz": [],
    }})
    eintrag, rufe = lauf(clips, fertig)
    neu = [e for k, e in eintrag.rankings.items() if k != "r1"][0]
    ids = [k["id"] for k in neu["plaetze"] + neu["ersatz"]]
    assert "c0" not in ids and "c0" not in rufe.analysiert

    vorgeschlagen = Zustand(rankings={"r1": {
        "login": "trymacs", "status": "vorgeschlagen", "erstellt": alt, "format": "rage", "jahr": None,
        "plaetze": [{"id": "c0"}], "ersatz": [],
    }})
    eintrag, _ = lauf(clips, vorgeschlagen)
    neu = [e for k, e in eintrag.rankings.items() if k != "r1"][0]
    assert "c0" in [k["id"] for k in neu["plaetze"] + neu["ersatz"]]


def test_reihum():
    voll = {f: True for f in FORMATE}
    voll["lost"] = False
    z = Zustand(rankings={"r": {"login": "trymacs", "format": "rage", "erstellt": "2026-12-08T14:00:00+00:00"}})
    assert naechstes_format(z, "trymacs", voll) == "lachflash"
    assert naechstes_format(Zustand(), "trymacs", voll) == "rage"
    assert naechstes_format(z, "trymacs", {f: False for f in FORMATE}) is None
    # reihum: nach dem letzten Format geht es bei vorn weiter
    z = Zustand(rankings={"r": {"login": "trymacs", "format": "vergessen", "erstellt": "2026-12-08T14:00:00+00:00"}})
    assert naechstes_format(z, "trymacs", voll) == "rage"
    # nur Vorschlaege desselben Streamers zaehlen
    z = Zustand(rankings={"r": {"login": "anderer", "format": "rage", "erstellt": "2026-12-08T14:00:00+00:00"}})
    assert naechstes_format(z, "trymacs", voll) == "rage"


def test_lauf_legt_eintrag_an_und_meldet():
    z, rufe = lauf([clip(i, 100 + i) for i in range(7)])
    assert len(z.rankings) == 1
    ranking_id, e = next(iter(z.rankings.items()))
    assert e["login"] == "trymacs" and e["format"] == "rage" and e["status"] == "vorgeschlagen"
    assert e["titel"] == "Top 5 Trymacs Rage Momente" and e["teil"] == 1 and e["jahr"] is None
    assert e["erstellt"] == JETZT.isoformat()
    assert len(e["plaetze"]) == 5 and len(e["ersatz"]) == 2
    assert [k["views"] for k in e["plaetze"]] == sorted(k["views"] for k in e["plaetze"])
    assert set(e["plaetze"][0]) == {
        "id", "titel", "views", "thumbnail_url", "dauer", "kurztitel", "kategorie",
        "start", "ende", "spitzen", "gesicht",
    }
    assert rufe.gemeldet == [(ranking_id, e)]


def test_teil_zaehlt_gerenderte_desselben_formats():
    alt = {"login": "trymacs", "format": "vergessen", "jahr": None, "erstellt": "2026-12-01T14:00:00+00:00",
           "plaetze": [], "ersatz": []}
    z = Zustand(rankings={
        "a": {**alt, "format": "rage", "status": "fertig"},
        "b": {**alt, "format": "rage", "status": "rendern"},
        "c": {**alt, "format": "rage", "status": "vorgeschlagen"},
        "d": {**alt, "format": "vergessen", "status": "fertig"},
    })
    # letzter Vorschlag "vergessen" (d, spaeter): die Rotation geht bei "rage" weiter
    z.rankings["d"]["erstellt"] = "2026-12-02T14:00:00+00:00"
    z, _ = lauf([clip(i, 100 + i) for i in range(7)], z)
    neu = [e for k, e in z.rankings.items() if k not in "abcd"][0]
    assert neu["format"] == "rage" and neu["teil"] == 3
    assert neu["titel"] == "Top 5 Trymacs Rage Momente Teil 3"


def test_einmal_pro_tag():
    liste = [clip(i, 100 + i) for i in range(7)]
    z, rufe = lauf(liste)
    z, rufe = lauf(liste, z, now=JETZT + timedelta(hours=1), rufe=rufe)
    assert len(z.rankings) == 1
    assert len(rufe.gemeldet) == 1


def test_kein_format_voll():
    z, rufe = lauf([clip(i, 100 + i) for i in range(3)])
    assert z.rankings == {}
    assert rufe.gemeldet == [] and rufe.hinweise == []


def test_download_fehler_kandidat():
    z, rufe = lauf([clip(i, 100 + i) for i in range(6)], ohne=("c0",))
    e = next(iter(z.rankings.values()))
    assert len(e["plaetze"]) == 5 and e["ersatz"] == []
    assert "c0" not in [k["id"] for k in e["plaetze"]]
    assert len(rufe.gemeldet) == 1


def test_jahresformat_geht_rueckwaerts():
    liste = [clip(i, 100 + i, created=datetime(2024, 5, 1 + i, tzinfo=timezone.utc)) for i in range(5)]
    z = Zustand(rankings={"x": {"login": "trymacs", "format": "momente", "status": "fertig",
                                "erstellt": "2026-12-08T14:00:00+00:00", "plaetze": [], "ersatz": []}})
    z, rufe = lauf(liste, z)
    e = [v for k, v in z.rankings.items() if k != "x"][0]
    assert e["format"] == "meistgesehen" and e["jahr"] == 2024
    assert e["titel"] == "Top 5 meistgesehene Trymacs Clips 2024"


def test_melden_fehler_wird_fehler_mit_hinweis():
    rufe = Rufe()
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])

    def kaputt(i, e):
        raise RuntimeError("ntfy weg")

    z = vorschlag.lauf(
        cfg, FakeTwitch([clip(i, 100 + i) for i in range(7)]), Zustand(), JETZT,
        rufe.analysieren, rufe.einschaetzen, kaputt, lambda t, x: rufe.hinweise.append((t, x)),
    )
    assert next(iter(z.rankings.values()))["status"] == "fehler"
    assert len(rufe.hinweise) == 1


def test_meldung_text_und_titel():
    titel, text = vorschlag.meldung_vorschlag({"titel": "Top 5 Trymacs Fails"})
    assert titel == "Ranking-Vorschlag: Top 5 Trymacs Fails"
    assert text == "5 Clips, tippen zum Anpassen und Rendern"


def test_analysefehler_je_clip_kippt_den_vorschlag_nicht(capsys):
    rufe = Rufe()
    original = rufe.analysieren

    def wirft(c, ohne=()):
        if c.id == "c0":
            raise ValueError("geheimer Inhalt")
        return original(c, ohne)

    rufe.analysieren = wirft
    z, rufe = lauf([clip(i, 100 + i) for i in range(7)], rufe=rufe)
    e = next(iter(z.rankings.values()))
    assert len(e["plaetze"]) == 5
    assert "c0" not in [k["id"] for k in e["plaetze"] + e["ersatz"]]
    assert len(rufe.gemeldet) == 1 and rufe.hinweise == []
    log = capsys.readouterr().err
    assert "c0" in log and "ValueError" in log and "geheimer Inhalt" not in log


def test_twitchfehler_je_streamer_andere_laufen_weiter():
    class Twitch2(FakeTwitch):
        def user_id(self, login):
            if login == "kaputt":
                raise RuntimeError("API weg")
            return "42"

    rufe = Rufe()
    cfg = Config(streamers=[Streamer("kaputt", "Kaputt", 1.0, 1), Streamer("trymacs", "Trymacs", 1.0, 1)])
    z = vorschlag.lauf(
        cfg, Twitch2([clip(i, 100 + i) for i in range(7)]), Zustand(), JETZT,
        rufe.analysieren, rufe.einschaetzen,
        lambda i, e: rufe.gemeldet.append((i, e)), lambda t, x: rufe.hinweise.append((t, x)),
    )
    assert [e["login"] for e in z.rankings.values()] == ["trymacs"]
    assert len(rufe.gemeldet) == 1
    assert len(rufe.hinweise) == 1 and "kaputt" in rufe.hinweise[0][0]
