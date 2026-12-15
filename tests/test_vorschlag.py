from dataclasses import replace
from datetime import datetime, timedelta, timezone

from clips import vorschlag
from clips.config import Config, Streamer
from clips.modell import Clip
from clips.moment import Bewertung
from clips.vorschlag import FORMATE, auswaehlen, formattitel, naechstes_format, verbraucht
from clips.zustand import Zustand

JETZT = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)


def kand(nr, views, kategorie="rage", punkte=8, verstaendlich=True, dauer=30.0, start=0.0, ende=14.0,
         jahr=None):
    k = {
        "id": f"k{nr}", "titel": f"Titel {nr}", "views": views, "thumbnail_url": "",
        "dauer": dauer, "kurztitel": f"Kurz {nr}", "kategorie": kategorie,
        "punkte": punkte, "verstaendlich": verstaendlich, "worum": "es geht um etwas",
        "kontext_start": start, "moment": (start + ende) / 2, "reaktion_ende": ende - 1.0,
        "start": start, "ende": ende, "layout": {"art": "breit", "gesichter": [], "spannen": []},
    }
    if jahr is not None:
        k["jahr"] = jahr
    return k


def k_mit_punkten(punkte, kategorie="rage", **kw):
    return [kand(i, 100 * (i + 1), kategorie=kategorie, punkte=p, **kw) for i, p in enumerate(punkte)]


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
    def __init__(self, punkte=8):
        self.analysiert = []
        self.bewertet = []
        self.gemeldet = []
        self.hinweise = []
        self.punkte = punkte

    def analysieren(self, c, ohne=()):
        self.analysiert.append(c.id)
        if c.id in ohne:
            return None
        return {"dauer": c.duration, "woerter": [], "spitzen": [],
                "layout": {"art": "breit", "gesichter": [], "spannen": []}}

    def bewerten(self, clips):
        self.bewertet.append([c["id"] for c in clips])
        punkte = self.punkte(clips) if callable(self.punkte) else {c["id"]: self.punkte for c in clips}
        return {
            c["id"]: Bewertung(
                punkte[c["id"]], True, "es geht um etwas", f"Kurz {c['id']}", "rage",
                2.0, 8.0, 12.0, "",
            )
            for c in clips
        }


def lauf(liste, z=None, now=JETZT, ohne=(), rufe=None):
    rufe = rufe or Rufe()
    z = z if z is not None else Zustand()
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])
    z = vorschlag.lauf(
        cfg, FakeTwitch(liste), z, now,
        lambda c: rufe.analysieren(c, ohne), rufe.bewerten,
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


def test_auswahl_reihenfolge_ersatz_und_kategorie():
    kandidaten = [kand(i, 100 * (i + 1)) for i in range(7)]
    plaetze, ersatz = auswaehlen(kandidaten, "rage", None)
    assert [k["views"] for k in plaetze] == [300, 400, 500, 600, 700]
    assert [k["views"] for k in ersatz] == [200, 100]
    kandidaten += [kand(i, 10, kategorie="lost") for i in range(10, 14)]
    plaetze, ersatz = auswaehlen(kandidaten, "rage", None)
    assert all(k["kategorie"] == "rage" for k in plaetze + ersatz)


def test_auswahl_nur_ueber_schwelle_und_verstaendlich():
    kandidaten = k_mit_punkten([9, 9, 9, 9, 6, 6, 9])
    kandidaten[6]["verstaendlich"] = False
    assert auswaehlen(kandidaten, "rage", None) is None
    kandidaten[6]["verstaendlich"] = True
    assert auswaehlen(kandidaten, "rage", None) is not None


def test_auswahl_plaetze_nach_punkten_platz1_zuletzt():
    p, _ = auswaehlen(k_mit_punkten([9, 7, 8, 10, 7]), "momente", None)
    assert [k["punkte"] for k in p] == [7, 7, 8, 9, 10]


def test_auswahl_gleichstand_nach_views():
    kandidaten = [kand(i, v, punkte=8) for i, v in enumerate([500, 100, 300, 200, 400, 600])]
    p, ersatz = auswaehlen(kandidaten, "momente", None)
    assert [k["views"] for k in p] == [200, 300, 400, 500, 600]
    assert [k["views"] for k in ersatz] == [100]


def test_auswahl_jahresformat_nach_views_trotz_punkten():
    views = [500, 100, 300, 200, 400, 600]
    kandidaten = [kand(i, v, punkte=7 + i % 3, jahr=2023) for i, v in enumerate(views)]
    p, _ = auswaehlen(kandidaten, "meistgesehen", 2023)
    assert [k["views"] for k in p] == sorted(k["views"] for k in p)
    assert [k["views"] for k in p] == [200, 300, 400, 500, 600]


def test_auswahl_tauscht_kurzen_gegen_laengeren_wenn_summe_zu_klein():
    # Die fuenf punktbesten haben je 11 s (dauer 11, kein Platz), Nr. 6 hat 20 s: 4 x 11 + 20 reicht
    kurz = [kand(i, 100 + i, punkte=10, dauer=11.0, ende=11.0) for i in range(5)]
    lang = kand(5, 100, punkte=8, dauer=30.0, start=0.0, ende=20.0)
    assert auswaehlen(kurz, "rage", None) is None
    p, _ = auswaehlen(kurz + [lang], "rage", None)
    assert "k5" in [k["id"] for k in p]
    assert len(p) == 5


def test_auswahl_ersatz_nur_ueber_schwelle_hoechstens_drei():
    kandidaten = k_mit_punkten([9, 9, 9, 9, 9, 8, 8, 8, 8, 6, 6])
    p, ersatz = auswaehlen(kandidaten, "rage", None)
    assert len(p) == 5 and len(ersatz) == 3
    assert all(k["punkte"] >= 7 for k in ersatz)
    p, ersatz = auswaehlen(k_mit_punkten([9, 9, 9, 9, 9, 8, 6, 6]), "rage", None)
    assert len(ersatz) == 1


def test_auswahl_jahr_und_zu_wenig():
    kandidaten = [kand(i, 100 + i, kategorie=None) for i in range(5)]
    for k in kandidaten[:2]:
        k["jahr"] = 2022
    for k in kandidaten[2:]:
        k["jahr"] = 2023
    assert auswaehlen(kandidaten, "meistgesehen", 2023) is None
    assert auswaehlen(kandidaten[:4], "rage", None) is None


def test_auswahl_laenge_unmoeglich():
    kurz = [kand(i, 100 + i, dauer=10.0, ende=10.0) for i in range(5)]  # 5 x 10 s = 50 s < 61,5 s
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
    assert set(e["plaetze"][0]) == set(vorschlag.GESPEICHERT)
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
        rufe.analysieren, rufe.bewerten, kaputt, lambda t, x: rufe.hinweise.append((t, x)),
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
        rufe.analysieren, rufe.bewerten,
        lambda i, e: rufe.gemeldet.append((i, e)), lambda t, x: rufe.hinweise.append((t, x)),
    )
    assert [e["login"] for e in z.rankings.values()] == ["trymacs"]
    assert len(rufe.gemeldet) == 1
    assert len(rufe.hinweise) == 1 and "kaputt" in rufe.hinweise[0][0]


def test_lauf_speichert_neue_felder():
    z, _ = lauf([clip(i, 100 + i) for i in range(7)])
    e = next(iter(z.rankings.values()))["plaetze"][0]
    assert {"punkte", "worum", "kontext_start", "moment", "reaktion_ende", "start", "ende", "layout"} <= e.keys()
    assert "spitzen" not in e and "gesicht" not in e
    assert e["layout"] == {"art": "breit", "gesichter": [], "spannen": []}


def test_lauf_ohne_modell_kein_vorschlag_mit_hinweis():
    rufe = Rufe()
    rufe.bewerten = lambda clips: None
    z, rufe = lauf([clip(i, 100 + i) for i in range(7)], rufe=rufe)
    assert z.rankings == {}
    assert rufe.hinweise == [("Ranking-Vorschlag ausgelassen: trymacs", "Sprachmodell nicht erreichbar")]
    assert rufe.gemeldet == []


def test_lauf_laedt_in_stufen_bis_genug():
    liste = [clip(i, 1000 - i) for i in range(30)]
    # die ersten 10 (nach Views c0 bis c9): nur 3 ueber der Schwelle; danach genug
    rufe = Rufe(punkte=lambda clips: {c["id"]: (7 if int(c["id"][1:]) < 3 else 5 if int(c["id"][1:]) < 10 else 8)
                                      for c in clips})
    z, rufe = lauf(liste, rufe=rufe)
    assert len(rufe.analysiert) == 20
    assert len(next(iter(z.rankings.values()))["plaetze"]) == 5


def test_lauf_hoechstens_pool_max_analysen():
    rufe = Rufe(punkte=5)  # nie ueber der Schwelle
    z, rufe = lauf([clip(i, 1000 - i) for i in range(60)], rufe=rufe)
    assert len(rufe.analysiert) == vorschlag.POOL_MAX
    assert z.rankings == {} and rufe.hinweise == []


def _lauf_mit_bild(liste, bildpruefen, rufe=None):
    rufe = rufe or Rufe()
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])
    vorschlag.lauf(
        cfg, FakeTwitch(liste), Zustand(), JETZT,
        lambda c: {**rufe.analysieren(c), "bilder": [(0.5, b"x")]}, rufe.bewerten,
        lambda i, e: rufe.gemeldet.append((i, e)), lambda t, x: rufe.hinweise.append((t, x)),
        bildpruefen,
    )
    return rufe


def test_bildpruefung_vor_auswahl_und_setzt_punkte():
    aufrufe = []

    def bildpruefen(eintrag, b, bilder):
        aufrufe.append((eintrag, bilder))
        # c0 ist laut Bild nicht zu sehen: Punkte runter, faellt unter die Schwelle
        return replace(b, punkte=3, verstaendlich=False) if eintrag["id"] == "c0" else b

    rufe = _lauf_mit_bild([clip(i, 100 + i) for i in range(7)], bildpruefen)
    assert len(aufrufe) == 7 and aufrufe[0][1] == [(0.5, b"x")]
    assert {"id", "titel", "dauer", "woerter", "worum"} <= set(aufrufe[0][0])
    ids = [k["id"] for k in rufe.gemeldet[0][1]["plaetze"]]
    assert "c0" not in ids and len(ids) == 5


def test_bild_anwenden_nur_beste_nach_punkten_und_views(monkeypatch):
    monkeypatch.setattr(vorschlag, "BILD_MAX", 2)
    roh = {f"c{i}": (clip(i, 100 + i), {"dauer": 30.0, "woerter": []}) for i in range(4)}
    punkte = {"c0": 9, "c1": 5, "c2": 9, "c3": 7}
    bew = {
        i: Bewertung(p, True, "w", "Kurz x", "rage", 2.0, 8.0, 12.0, "") for i, p in punkte.items()
    }
    gesehen = []

    def bildpruefen(eintrag, b, bilder):
        gesehen.append(eintrag["id"])
        return replace(b, punkte=1)

    ergebnis = vorschlag._bild_anwenden(bew, roh, bildpruefen)
    assert gesehen == ["c2", "c0"]  # gleiche Punkte: mehr Views zuerst
    assert ergebnis["c2"].punkte == ergebnis["c0"].punkte == 1
    assert ergebnis["c3"].punkte == 7 and ergebnis["c1"].punkte == 5


def _cfg_quelle(quelle, quellen=("https://y/@x/videos",)):
    return Config(
        streamers=[Streamer("trymacs", "Trymacs", 1.0, 1, bestof_quellen=list(quellen))],
        ranking_quelle=quelle,
    )


def test_quelle_heute_beide_wechselt():
    cfg = _cfg_quelle("beide")
    # Kein Ranking: gilt als twitch, heute also bestof.
    assert vorschlag.quelle_heute(cfg, Zustand(), "trymacs") == "bestof"
    z = Zustand(rankings={
        "a": {"login": "trymacs", "erstellt": "2026-12-08T14:00:00+00:00", "quelle": "bestof"},
        "b": {"login": "anderer", "erstellt": "2026-12-09T14:00:00+00:00", "quelle": "twitch"},
    })
    assert vorschlag.quelle_heute(cfg, z, "trymacs") == "twitch"
    z.rankings["c"] = {"login": "trymacs", "erstellt": "2026-12-09T14:00:00+00:00", "quelle": "twitch"}
    assert vorschlag.quelle_heute(cfg, z, "trymacs") == "bestof"
    # Eintrag ohne Feld quelle gilt als twitch.
    z2 = Zustand(rankings={"d": {"login": "trymacs", "erstellt": "2026-12-09T14:00:00+00:00"}})
    assert vorschlag.quelle_heute(cfg, z2, "trymacs") == "bestof"


def test_quelle_heute_fest():
    assert vorschlag.quelle_heute(_cfg_quelle("bestof"), Zustand(), "trymacs") == "bestof"
    assert vorschlag.quelle_heute(_cfg_quelle("twitch"), Zustand(), "trymacs") == "twitch"


def test_quelle_heute_ohne_quellen_twitch():
    assert vorschlag.quelle_heute(_cfg_quelle("bestof", quellen=()), Zustand(), "trymacs") == "twitch"


def test_actions_lauf_ueberspringt_bestof():
    rufe = Rufe()
    z = Zustand()
    vorschlag.lauf(
        _cfg_quelle("bestof"), FakeTwitch([clip(i, 100 + i) for i in range(7)]), z, JETZT,
        lambda c: rufe.analysieren(c), rufe.bewerten,
        lambda i, e: rufe.gemeldet.append((i, e)),
        lambda t, x: rufe.hinweise.append((t, x)),
    )
    assert z.rankings == {} and rufe.analysiert == [] and rufe.hinweise == []


def test_actions_lauf_twitch_laeuft():
    rufe = Rufe()
    z = Zustand()
    vorschlag.lauf(
        _cfg_quelle("twitch"), FakeTwitch([clip(i, 100 + i) for i in range(7)]), z, JETZT,
        lambda c: rufe.analysieren(c), rufe.bewerten,
        lambda i, e: rufe.gemeldet.append((i, e)),
        lambda t, x: rufe.hinweise.append((t, x)),
    )
    assert len(z.rankings) == 1
    assert next(iter(z.rankings.values()))["quelle"] == "twitch"
