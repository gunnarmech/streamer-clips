from datetime import datetime, timezone

from clips.zustand import Zustand, laden, speichern, tag


def test_rundreise(tmp_path):
    z = Zustand(
        clips={
            "a": {
                "status": "gemeldet",
                "art": "frisch",
                "login": "trymacs",
                "titel": "Größter Fail überhaupt",
                "views": 100,
                "erstellt": "2026-11-30T10:00:00+00:00",
                "gemeldet_am": "2026-11-30T10:05:00+00:00",
                "heiss": False,
                "moment": "v1@3",
                "asset_url": None,
            }
        },
        live_zuletzt={"trymacs": "2026-11-30T09:00:00+00:00"},
        meldungen={"trymacs|2026-11-30": 2},
        archiv_bis={"trymacs": "2026-11-01T00:00:00+00:00"},
        uploads=["2026-11-30T10:10:00+00:00"],
    )
    speichern(z, tmp_path)
    assert laden(tmp_path) == z
    assert "ü" in (tmp_path / "clips.json").read_text(encoding="utf-8")


def test_leerer_ordner(tmp_path):
    assert laden(tmp_path) == Zustand()


def test_tag_berlin():
    assert tag(datetime(2026, 11, 30, 23, 30, tzinfo=timezone.utc)) == "2026-12-01"


def test_rankings_rundreise(tmp_path):
    kandidat = {
        "id": "k1", "titel": "Größter Rage", "views": 5, "thumbnail_url": "u", "dauer": 30.0,
        "kurztitel": "Tastatur fliegt", "kategorie": "rage", "start": 1.0, "ende": 13.0,
        "spitzen": [4.5], "gesicht": [10, 20, 30, 40],
    }
    z = Zustand(rankings={
        "trymacs-2026-12-09": {
            "login": "trymacs", "format": "rage", "titel": "Top 5 Trymacs Rage Momente",
            "teil": 1, "jahr": None, "status": "vorgeschlagen",
            "erstellt": "2026-12-09T14:00:00+00:00", "plaetze": [kandidat], "ersatz": [],
        }
    })
    speichern(z, tmp_path)
    assert laden(tmp_path) == z
    assert (tmp_path / "rankings.json").exists()
    assert "ö" in (tmp_path / "rankings.json").read_text(encoding="utf-8")


def _bestof_eintrag():
    return {
        "titel": "Größte Momente", "kanal": "Kanal", "hochgeladen": "2026-12-01", "login": "trymacs",
        "status": "offen", "erstellt": "2026-12-15T10:00:00+00:00",
        "segmente": [{
            "id": "s1", "start": 1.0, "ende": 9.5, "heat": 0.8, "text": "Das ist krass",
            "woerter": [["Das", 0.0, 0.3], ["ist", 0.3, 0.5]], "verwendet": False,
        }],
    }


def test_bestof_rundreise(tmp_path):
    z = Zustand(bestof={"vid1": _bestof_eintrag()})
    speichern(z, tmp_path)
    assert laden(tmp_path) == z
    assert (tmp_path / "bestof.json").exists()
    assert "ö" in (tmp_path / "bestof.json").read_text(encoding="utf-8")


def test_fehlende_datei_leer(tmp_path):
    speichern(Zustand(), tmp_path)
    (tmp_path / "bestof.json").unlink()
    assert laden(tmp_path).bestof == {}
