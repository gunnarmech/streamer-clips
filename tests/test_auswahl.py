from datetime import datetime, timedelta, timezone

from clips.auswahl import archiv_auswahl, frische_auswahl, views_pro_minute
from clips.config import Streamer
from clips.modell import Clip
from clips.zustand import Zustand

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
S = Streamer("trymacs", "Trymacs", 30, 1500)


def clip(**o):
    felder = dict(
        id="c1",
        url="https://clips.twitch.tv/c1",
        broadcaster_login="trymacs",
        title="t",
        view_count=100,
        created_at=NOW - timedelta(minutes=10),
        duration=30.0,
        video_id=None,
        vod_offset=None,
        thumbnail_url="",
    )
    felder.update(o)
    return Clip(**felder)


def _bekannt(**o):
    e = {"status": "gemeldet", "moment": "x"}
    e.update(o)
    return e


def test_vpm_mindestens_5_minuten():
    c = clip(view_count=100, created_at=NOW - timedelta(minutes=1))
    assert views_pro_minute(c, NOW) == 20.0


def test_null_offset_eigener_moment():
    cs = [clip(id="a", view_count=1000), clip(id="b", view_count=1000)]
    assert len(frische_auswahl(cs, S, Zustand(), NOW)) == 2


def test_gleicher_moment_ein_treffer():
    cs = [
        clip(id="a", video_id="v", vod_offset=100, view_count=50),
        clip(id="b", video_id="v", vod_offset=110, view_count=400),
        clip(id="c", video_id="v", vod_offset=115, view_count=60),
    ]
    t = frische_auswahl(cs, S, Zustand(), NOW)
    assert len(t) == 1
    assert t[0].clip.id == "b"
    assert t[0].clips_im_moment == 3
    assert t[0].heiss is True


def test_schwelle():
    c = clip(view_count=500, created_at=NOW - timedelta(minutes=50))
    assert views_pro_minute(c, NOW) == 10
    assert frische_auswahl([c], S, Zustand(), NOW) == []


def test_bekannt_wird_uebersprungen():
    c = clip(id="a", view_count=1000)
    assert frische_auswahl([c], S, Zustand(clips={"a": _bekannt()}), NOW) == []
    c2 = clip(id="b", video_id="v", vod_offset=65, view_count=1000)
    z = Zustand(clips={"z": _bekannt(moment="v@2")})
    assert frische_auswahl([c2], S, z, NOW) == []


def test_tageskontingent():
    cs = [clip(id=i, view_count=1000 + n) for n, i in enumerate("abc")]
    z = Zustand(meldungen={"trymacs|2026-11-30": 9})
    assert len(frische_auswahl(cs, S, z, NOW)) == 1


def test_archiv_top_views_ungesehen():
    cs = [clip(id=str(i), view_count=v) for i, v in enumerate([10, 50, 40, 30, 20])]
    z = Zustand(clips={"1": _bekannt()})
    assert [c.id for c in archiv_auswahl(cs, z, 3)] == ["2", "3", "4"]


def test_archiv_ein_clip_pro_moment():
    cs = [
        clip(id="a", video_id="v", vod_offset=100, view_count=500),
        clip(id="b", video_id="v", vod_offset=110, view_count=900),
        clip(id="c", video_id="v", vod_offset=115, view_count=800),
        clip(id="d", view_count=100),
        clip(id="e", view_count=50),
    ]
    erg = archiv_auswahl(cs, Zustand(), 3)
    assert [c.id for c in erg] == ["b", "d", "e"]


def test_archiv_bekannter_moment():
    cs = [
        clip(id="a", video_id="v", vod_offset=100, view_count=500),
        clip(id="d", view_count=100),
    ]
    z = Zustand(clips={"z": _bekannt(moment="v@3")})
    assert [c.id for c in archiv_auswahl(cs, z, 3)] == ["d"]
