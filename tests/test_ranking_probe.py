import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from ranking_probe import bericht, optionen, probe_titel  # noqa: E402


def test_bericht_enthaelt_alle_felder():
    zeile = {
        "id": "ClipA", "titel": "Mew im Anflug", "punkte": 8, "verstaendlich": True,
        "worum": "Er faengt ein Mew", "kurztitel": "Mew gefangen",
        "kontext_start": 1.5, "moment": 6.25, "reaktion_ende": 9.0, "start": 1.0, "ende": 11.5,
    }
    text = bericht([zeile, {**zeile, "id": "ClipB", "punkte": 3, "verstaendlich": False}])
    for erwartet in (
        "ClipA", "ClipB", "Mew im Anflug", "Punkte 8", "Punkte 3", "verstaendlich ja",
        "verstaendlich nein", "Er faengt ein Mew", "Mew gefangen", "kontext_start 1.5",
        "moment 6.25", "reaktion_ende 9.0", "Grundfenster 1.0 bis 11.5",
    ):
        assert erwartet in text


def test_optionen_trennt_name_von_ids():
    assert optionen(["A", "--name", "Trymacs", "B"]) == (["A", "B"], "Trymacs")
    assert optionen(["A", "B"]) == (["A", "B"], None)


def test_probe_titel_wie_produktion():
    assert probe_titel("Trymacs") == "Top 5 Trymacs Momente"


def test_bericht_bildzeile():
    from clips.bild import BildBefund

    zeile = {
        "id": "ClipA", "titel": "Mew", "punkte": 3, "verstaendlich": False, "worum": "w",
        "kurztitel": "k", "kontext_start": 1.0, "moment": 2.0, "reaktion_ende": 3.0,
        "start": 1.0, "ende": 4.0,
    }
    text = bericht([
        {**zeile, "bild": BildBefund(False, "Man sieht keine Karte", None)},
        {**zeile, "id": "ClipB", "bild": BildBefund(True, "Karte wird gezogen", 10.5)},
        {**zeile, "id": "ClipC", "bild": None},
    ])
    assert "Bild: sichtbar nein, Man sieht keine Karte, moment keiner" in text
    assert "Bild: sichtbar ja, Karte wird gezogen, moment 10.5" in text
    assert "Bild: nicht geprueft" in text
