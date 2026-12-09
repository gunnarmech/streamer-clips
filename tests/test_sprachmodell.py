import json
import logging

import responses

from clips.sprachmodell import KATEGORIEN, SCHLUESSELWOERTER, einschaetzen

URL = "https://openrouter.ai/api/v1/chat/completions"
GEHEIM = "sk-or-GEHEIM123"


def _antwort(inhalt: str) -> dict:
    return {"choices": [{"message": {"content": inhalt}}]}


def _clip(id_="c1", titel="Trymacs Ausraster", text="er schreit"):
    return {"id": id_, "titel": titel, "text": text}


def test_konstanten():
    assert set(KATEGORIEN) == {"rage", "lost", "lachflash", "fails"}
    assert set(SCHLUESSELWOERTER) == set(KATEGORIEN)


@responses.activate
def test_modell_antwort():
    inhalt = json.dumps({"c1": {"kategorie": "rage", "kurztitel": "  Kleine   Trinkpause "}})
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    erg = einschaetzen([_clip()], ["m1:free"], GEHEIM)
    assert erg == {"c1": {"kategorie": "rage", "kurztitel": "Kleine Trinkpause"}}
    anfrage = responses.calls[0].request
    assert anfrage.headers["Authorization"] == f"Bearer {GEHEIM}"
    assert json.loads(anfrage.body)["model"] == "m1:free"


@responses.activate
def test_codezaun_wird_entfernt():
    inhalt = "```json\n" + json.dumps({"c1": {"kategorie": "fails", "kurztitel": "Pizza Ananas"}}) + "\n```"
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    erg = einschaetzen([_clip()], ["m1:free"], GEHEIM)
    assert erg["c1"] == {"kategorie": "fails", "kurztitel": "Pizza Ananas"}


@responses.activate
def test_kaputtes_json_rueckfall():
    responses.add(responses.POST, URL, json=_antwort("Tut mir leid, kein JSON."))
    responses.add(responses.POST, URL, status=429, json={"error": "limit"})
    erg = einschaetzen([_clip()], ["m1:free", "m2:free"], GEHEIM)
    assert erg == {"c1": {"kategorie": "rage", "kurztitel": "Trymacs Ausraster"}}
    assert len(responses.calls) == 2


@responses.activate
def test_ohne_schluessel():
    erg = einschaetzen([_clip(), _clip("c2", "Lachflash pur", "")], ["m1:free"], None)
    assert len(responses.calls) == 0
    assert erg["c1"]["kategorie"] == "rage"
    assert erg["c2"] == {"kategorie": "lachflash", "kurztitel": "Lachflash pur"}


@responses.activate
def test_fehler_ohne_schluessel_im_text(caplog):
    responses.add(responses.POST, URL, status=500, body=f"Fehler fuer Bearer {GEHEIM}")
    with caplog.at_level(logging.DEBUG):
        erg = einschaetzen([_clip()], ["m1:free"], GEHEIM)
    assert erg["c1"]["kategorie"] == "rage"
    assert GEHEIM not in caplog.text
    assert GEHEIM not in json.dumps(erg)


@responses.activate
def test_unbekannte_kategorie():
    inhalt = json.dumps({"c1": {"kategorie": "drama", "kurztitel": "Grosses Theater"}})
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    erg = einschaetzen([_clip(titel="nichts", text="nichts")], ["m1:free"], GEHEIM)
    assert erg["c1"] == {"kategorie": None, "kurztitel": "Grosses Theater"}


@responses.activate
def test_fehlende_ids_ueber_rueckfall():
    inhalt = json.dumps({"c1": {"kategorie": "lost", "kurztitel": "Ganz verwirrt"}})
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    erg = einschaetzen([_clip(), _clip("c2", "Epischer Fail", "")], ["m1:free"], GEHEIM)
    assert erg["c1"]["kategorie"] == "lost"
    assert erg["c2"] == {"kategorie": "fails", "kurztitel": "Epischer Fail"}
    assert len(responses.calls) == 1


@responses.activate
def test_kategorie_kein_string():
    inhalt = json.dumps({"c1": {"kategorie": ["rage"], "kurztitel": "Grosses Theater"}})
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    erg = einschaetzen([_clip(titel="nichts", text="nichts")], ["m1:free"], GEHEIM)
    assert erg["c1"] == {"kategorie": None, "kurztitel": "Grosses Theater"}


@responses.activate
def test_kurztitel_leer_oder_kein_string_nimmt_twitch_titel():
    inhalt = json.dumps(
        {
            "c1": {"kategorie": "rage", "kurztitel": ""},
            "c2": {"kategorie": "fails", "kurztitel": 42},
            "c3": {"kategorie": None, "kurztitel": ["a"]},
            "c4": {"kategorie": None, "kurztitel": None},
        }
    )
    responses.add(responses.POST, URL, json=_antwort(inhalt))
    clips = [_clip(f"c{i}", f"Titel {i}", "") for i in range(1, 5)]
    erg = einschaetzen(clips, ["m1:free"], GEHEIM)
    assert [erg[f"c{i}"]["kurztitel"] for i in range(1, 5)] == [f"Titel {i}" for i in range(1, 5)]
    assert erg["c1"]["kategorie"] == "rage"
    assert erg["c2"]["kategorie"] == "fails"
