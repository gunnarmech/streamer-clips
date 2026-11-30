from datetime import datetime, timedelta, timezone
from pathlib import Path

from clips import suche
from clips.auswahl import Treffer
from clips.bauen import DownloadFehler
from clips.config import Config, Streamer
from clips.modell import Clip
from clips.zustand import Zustand, tag

JETZT = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def clip(nr: int, views: int = 2000, minuten: int = 30) -> Clip:
    return Clip(
        id=f"c{nr}", url=f"https://clips.twitch.tv/c{nr}", broadcaster_login="trymacs",
        title=f"Titel {nr}", view_count=views, created_at=JETZT - timedelta(minutes=minuten),
        duration=30.0, video_id=f"v{nr}", vod_offset=1000 * nr, thumbnail_url="",
    )


class FakeTwitch:
    def __init__(self, live: bool, liste: list[Clip]):
        self.live = live
        self.liste = liste
        self.clip_aufrufe = 0

    def is_live(self, login):
        return self.live

    def user_id(self, login):
        return "42"

    def clips(self, broadcaster_id, login, start, ende, limit=100):
        self.clip_aufrufe += 1
        return list(self.liste)


class Spuren:
    def __init__(self, bauen_fehler=None):
        self.gebaut, self.hochgeladen, self.gemeldet, self.hinweise = [], [], [], []
        self.bauen_fehler = bauen_fehler

    def bauen(self, c):
        self.gebaut.append(c.id)
        if self.bauen_fehler:
            raise self.bauen_fehler
        return Path(f"{c.id}.mp4")

    def hochladen(self, pfad):
        self.hochgeladen.append(pfad)
        return f"https://asset/{pfad.name}"

    def melden(self, treffer, url):
        self.gemeldet.append((treffer, url))

    def hinweis(self, titel, text):
        self.hinweise.append((titel, text))


def cfg():
    return Config(streamers=[Streamer("trymacs", "Trymacs", 1.0, 1)])


def lauf(twitch, z, s):
    return suche.lauf(cfg(), twitch, z, JETZT, s.bauen, s.hochladen, s.melden, s.hinweis)


def test_nicht_live_kein_abruf():
    t = FakeTwitch(False, [clip(1)])
    lauf(t, Zustand(), Spuren())
    assert t.clip_aufrufe == 0


def test_nachlauf():
    t = FakeTwitch(False, [clip(1)])
    z = Zustand(live_zuletzt={"trymacs": (JETZT - timedelta(minutes=60)).isoformat()})
    lauf(t, z, Spuren())
    assert t.clip_aufrufe == 1
    t2 = FakeTwitch(False, [clip(1)])
    z2 = Zustand(live_zuletzt={"trymacs": (JETZT - timedelta(minutes=180)).isoformat()})
    lauf(t2, z2, Spuren())
    assert t2.clip_aufrufe == 0


def test_live_setzt_live_zuletzt():
    z = lauf(FakeTwitch(True, []), Zustand(), Spuren())
    assert z.live_zuletzt["trymacs"] == JETZT.isoformat()


def test_treffer_wird_gemeldet():
    s = Spuren()
    z = lauf(FakeTwitch(True, [clip(1)]), Zustand(), s)
    assert (len(s.gebaut), len(s.hochgeladen), len(s.gemeldet)) == (1, 1, 1)
    e = z.clips["c1"]
    assert e["status"] == "gemeldet" and e["art"] == "frisch"
    assert e["asset_url"] == "https://asset/c1.mp4"
    assert e["moment"] == "v1@33"
    assert isinstance(s.gemeldet[0][0], Treffer)
    assert s.gemeldet[0][1] == "https://asset/c1.mp4"
    assert z.meldungen[f"trymacs|{tag(JETZT)}"] == 1


def test_download_fehler_einmal_hinweis():
    s = Spuren(DownloadFehler("kaputt"))
    t = FakeTwitch(True, [clip(1)])
    z = lauf(t, Zustand(), s)
    assert len(s.hinweise) == 1 and z.clips["c1"]["status"] == "fehler"
    assert s.gemeldet == []
    lauf(t, z, s)
    assert s.gebaut == ["c1"] and len(s.hinweise) == 1


def test_anderer_fehler_beim_bauen_weiter_mit_naechstem():
    s = Spuren()

    def bauen(c):
        s.gebaut.append(c.id)
        if c.id == "c1":
            raise RuntimeError("ffmpeg")
        return Path(f"{c.id}.mp4")

    z = suche.lauf(cfg(), FakeTwitch(True, [clip(1, 3000), clip(2, 2000)]), Zustand(), JETZT,
                   bauen, s.hochladen, s.melden, s.hinweis)
    assert s.gebaut == ["c1", "c2"]
    assert z.clips["c1"]["status"] == "fehler" and z.clips["c2"]["status"] == "gemeldet"
    assert len(s.hinweise) == 1


def test_zweiter_lauf_meldet_nicht_doppelt():
    s = Spuren()
    t = FakeTwitch(True, [clip(1)])
    z = lauf(t, Zustand(), s)
    lauf(t, z, s)
    assert len(s.gemeldet) == 1


def test_text_frisch():
    t = Treffer(clip(1, views=2000, minuten=30), 1, False)
    assert suche.meldung_frisch(t, "Trymacs", JETZT) == (
        "Trymacs: Titel 1", "2000 Views in 30 Min")
    t = Treffer(clip(1, views=2000, minuten=30), 3, True)
    assert suche.meldung_frisch(t, "Trymacs", JETZT)[1] == (
        "2000 Views in 30 Min | HEISS, schnell sein")


def test_env_fehlt_nennt_namen_ohne_werte(monkeypatch):
    for n in suche.ENV_NAMEN:
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("NTFY_KANAL", "geheim-kanal")
    fehlt = suche.fehlende_umgebung()
    assert "TWITCH_CLIENT_ID" in fehlt and "NTFY_KANAL" not in fehlt


def test_melden_fehler_buchen_fehler_und_weiter():
    s = Spuren()
    ersteller = s.melden

    def melden(treffer, url):
        if treffer.clip.id == "c1":
            raise RuntimeError("ntfy down")
        ersteller(treffer, url)

    def hinweis(titel, text):
        raise RuntimeError("auch ntfy")

    t = FakeTwitch(True, [clip(1, 3000), clip(2, 2000)])
    z = suche.lauf(cfg(), t, Zustand(), JETZT, s.bauen, s.hochladen, melden, hinweis)
    assert z.clips["c1"]["status"] == "fehler"
    assert z.clips["c2"]["status"] == "gemeldet"
    assert z.meldungen[f"trymacs|{tag(JETZT)}"] == 1
    gebaut = len(s.gebaut)
    suche.lauf(cfg(), t, z, JETZT, s.bauen, s.hochladen, melden, hinweis)
    assert len(s.gebaut) == gebaut and len(s.gemeldet) == 1


def test_sichern_nach_jedem_clip():
    s = Spuren()
    staende = []
    suche.lauf(cfg(), FakeTwitch(True, [clip(1, 3000), clip(2, 2000)]), Zustand(), JETZT,
               s.bauen, s.hochladen, s.melden, s.hinweis,
               lambda z: staende.append(sorted(z.clips)))
    assert staende == [["c1"], ["c1", "c2"]]
