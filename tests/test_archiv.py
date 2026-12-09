from datetime import datetime, timedelta, timezone
from pathlib import Path

from clips import archiv
from clips.config import Config, Streamer
from clips.modell import Clip
from clips.zustand import Zustand

JETZT = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
UNTERGRENZE = datetime(2016, 1, 1, tzinfo=timezone.utc)


def clip(nr: int, alter_tage: float, views: int = 1000) -> Clip:
    return Clip(
        id=f"a{nr}", url="", broadcaster_login="trymacs", title=f"Alt {nr}",
        view_count=views + nr, created_at=JETZT - timedelta(days=alter_tage),
        duration=30.0, video_id=f"v{nr}", vod_offset=1000 * nr, thumbnail_url="",
    )


class FakeTwitch:
    def __init__(self, liste):
        self.liste = liste
        self.fenster = []

    def user_id(self, login):
        return "42"

    def clips(self, broadcaster_id, login, start, ende, limit=100):
        self.fenster.append((start, ende, limit))
        return [c for c in self.liste if start <= c.created_at < ende]


def lauf(twitch, z, now=JETZT):
    gemeldet = []
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])
    z = archiv.lauf(
        cfg, twitch, z, now,
        lambda c: Path(f"{c.id}.mp4"),
        lambda p: f"https://asset/{p.name}",
        lambda c, url: gemeldet.append((c, url)),
        lambda t, x: None,
    )
    return z, gemeldet


def test_drei_pro_tag():
    t = FakeTwitch([clip(i, 35 + i) for i in range(10)])
    z, gemeldet = lauf(t, Zustand())
    assert len(gemeldet) == 3
    assert all(e["art"] == "archiv" and e["status"] == "gemeldet" for e in z.clips.values())
    assert t.fenster[0][2] == 100
    # Fenster nicht leergemeldet: archiv_bis bleibt am Start.
    assert "trymacs" not in z.archiv_bis


def test_naechstes_fenster():
    liste = [clip(0, 35)] + [clip(i, 70 + i) for i in range(1, 6)]
    t = FakeTwitch(liste)
    z, gemeldet = lauf(t, Zustand())
    assert len(gemeldet) == 3
    assert len(t.fenster) == 2
    assert t.fenster[1][1] == t.fenster[0][0]
    assert datetime.fromisoformat(z.archiv_bis["trymacs"]) == t.fenster[0][0]


def test_untergrenze_2016():
    t = FakeTwitch([])
    start = datetime(2016, 1, 10, tzinfo=timezone.utc)
    z, gemeldet = lauf(t, Zustand(archiv_bis={"trymacs": start.isoformat()}))
    assert gemeldet == []
    assert all(s >= UNTERGRENZE for s, _, _ in t.fenster)
    assert z.archiv_bis["trymacs"] == UNTERGRENZE.isoformat()
    t2 = FakeTwitch([])
    lauf(t2, z)
    assert t2.fenster == []


def test_hoechstens_sechs_fenster():
    t = FakeTwitch([])
    lauf(t, Zustand())
    assert len(t.fenster) == 6


def test_text_archiv():
    c = clip(1, 5, views=1233)
    assert archiv.meldung_archiv(c, "Trymacs") == (
        "Vergessen: Trymacs: Alt 1", "1234 Views, vom 25.11.2026")


def _lauf_mit(twitch, z, melden, sichern=None):
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])
    hinweise = []

    def hinweis(t, x):
        hinweise.append(t)
        raise RuntimeError("ntfy down")

    z = archiv.lauf(cfg, twitch, z, JETZT, lambda c: Path(f"{c.id}.mp4"),
                    lambda p: f"https://asset/{p.name}", melden, hinweis, sichern)
    return z, hinweise


def test_melden_fehler_buchen_fehler():
    t = FakeTwitch([clip(i, 35 + i) for i in range(10)])
    gemeldet = []

    def melden(c, url):
        if not gemeldet and not getattr(melden, "schon", False):
            melden.schon = True
            raise RuntimeError("ntfy down")
        gemeldet.append(c.id)

    z, hinweise = _lauf_mit(t, Zustand(), melden)
    fehler = [k for k, e in z.clips.items() if e["status"] == "fehler"]
    assert len(fehler) == 1 and len(hinweise) == 1
    assert len(gemeldet) == 2  # restliche Clips der Auswahl werden trotzdem gemeldet
    z2, _ = _lauf_mit(t, z, melden)
    assert len(gemeldet) == 5 and len(set(gemeldet)) == 5 and fehler[0] not in gemeldet


def test_sichern_nach_jedem_clip():
    t = FakeTwitch([clip(i, 35 + i) for i in range(10)])
    staende = []
    _lauf_mit(t, Zustand(), lambda c, u: None, lambda z: staende.append(len(z.clips)))
    assert staende == [1, 2, 3]


def lauf_klassiker(twitch, z, klassiker=1, now=JETZT):
    gemeldet = []
    cfg = Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)], archiv_pro_tag=0,
                 klassiker_pro_tag=klassiker)
    z = archiv.lauf(
        cfg, twitch, z, now,
        lambda c: Path(f"{c.id}.mp4"),
        lambda p: f"https://asset/{p.name}",
        lambda c, url: gemeldet.append((c, url)),
        lambda t, x: None,
    )
    return z, gemeldet


def test_klassiker_meistgesehener_aller_zeiten():
    liste = [clip(1, 2000, views=500000), clip(2, 900, views=900000), clip(3, 40, views=5000)]
    t = FakeTwitch(liste)
    z, gemeldet = lauf_klassiker(t, Zustand())
    assert [c.id for c, _ in gemeldet] == ["a2"]
    assert z.clips["a2"]["art"] == "klassiker"
    assert t.fenster[-1][0] == UNTERGRENZE and t.fenster[-1][1] == JETZT


def test_klassiker_nicht_doppelt_und_nicht_aus_ranking():
    liste = [clip(1, 2000, views=500000), clip(2, 900, views=900000), clip(3, 800, views=400000)]
    z = Zustand()
    z.rankings["r1"] = {"status": "fertig", "plaetze": [{"id": "a1"}], "ersatz": []}
    z, erst = lauf_klassiker(FakeTwitch(liste), z)
    z, dann = lauf_klassiker(FakeTwitch(liste), z)
    assert [c.id for c, _ in erst] == ["a2"]
    assert [c.id for c, _ in dann] == ["a3"]


def test_klassiker_aus():
    t = FakeTwitch([clip(1, 2000, views=500000)])
    z, gemeldet = lauf_klassiker(t, Zustand(), klassiker=0)
    assert gemeldet == []


def test_meldung_klassiker_titel():
    titel, _ = archiv.meldung_archiv(clip(1, 2000), "Trymacs", art="klassiker")
    assert titel.startswith("Klassiker: Trymacs: ")
