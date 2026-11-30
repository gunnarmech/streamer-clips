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
