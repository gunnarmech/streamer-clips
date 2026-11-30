from clips import abend
from clips.zustand import Zustand

DATUM = "2026-11-30"


def eintrag(views, status="gemeldet", heiss=False, login="a", gemeldet="2026-11-30T10:00:00+00:00"):
    return {
        "status": status, "login": login, "titel": f"Titel {views}", "views": views,
        "heiss": heiss, "gemeldet_am": gemeldet,
    }


def test_kein_tag_keine_nachricht():
    z = Zustand(clips={
        "alt": eintrag(10, gemeldet="2026-11-29T10:00:00+00:00"),
        "fehler": eintrag(20, status="fehler"),
    })
    assert abend.text(z, DATUM) is None
    assert abend.text(Zustand(), DATUM) is None


def test_zusammenfassung():
    z = Zustand(clips={
        "c1": eintrag(100, heiss=True),
        "c2": eintrag(200),
        "c3": eintrag(300, heiss=True),
        "c4": eintrag(400),
        "c5": eintrag(500),
        "c6": eintrag(900, status="hochgeladen"),
    })
    zeilen = abend.text(z, DATUM, {"a": "Anna"}).splitlines()
    assert zeilen[0] == "6 Clips heute, 2 heiß, 1 im Postfach"
    assert zeilen[1:] == [
        "Anna: Titel 500 (500)", "Anna: Titel 400 (400)", "Anna: Titel 300 (300)",
        "Anna: Titel 200 (200)", "Anna: Titel 100 (100)",
    ]


def test_berliner_datum_und_login_als_name():
    # 23:30 UTC am 29.11. ist 00:30 Berlin am 30.11.
    z = Zustand(clips={"c1": eintrag(5, login="bob", gemeldet="2026-11-29T23:30:00+00:00")})
    assert abend.text(z, DATUM) == "1 Clips heute, 0 heiß, 0 im Postfach\nbob: Titel 5 (5)"


def test_verarbeitung_zaehlt_als_im_postfach():
    z = Zustand(clips={
        "c1": eintrag(10, status="verarbeitung"),
        "c2": eintrag(20),
    })
    zeilen = abend.text(z, DATUM).splitlines()
    assert zeilen[0] == "2 Clips heute, 0 heiß, 1 im Postfach"
    assert zeilen[1:] == ["a: Titel 20 (20)"]


def test_abend_datum_verspaetet_noch_vortag():
    from datetime import datetime, timezone

    # 22:00 Berlin: normaler Lauf, gleicher Tag
    assert abend.abend_datum(datetime(2026, 11, 30, 21, 0, tzinfo=timezone.utc)) == "2026-11-30"
    # 00:30 Berlin am 01.12. (23:30 UTC): verspaetet, zaehlt noch zum 30.11.
    assert abend.abend_datum(datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)) == "2026-11-30"
