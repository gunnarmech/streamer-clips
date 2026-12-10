import json
import logging

import responses

from clips.sprachmodell import (
    KATEGORIEN,
    SCHLUESSELWOERTER,
    einschaetzen,
    ueberschrift,
    ueberschrift_rueckfall,
)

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


def _ueb(text: str) -> dict:
    return _antwort(json.dumps({"ueberschrift": text}))


def test_rueckfall_nichtssagend():
    assert ueberschrift_rueckfall("o7") is None
    assert ueberschrift_rueckfall("hahahah") is None
    assert ueberschrift_rueckfall("Ronaldo") is None
    assert ueberschrift_rueckfall("Nici wird auf der Bühne geschlagen") is None  # 34 Zeichen
    assert ueberschrift_rueckfall("Flugschule mit Trymacs") == "Flugschule mit Trymacs"


@responses.activate
def test_ueberschrift_erstes_modell():
    responses.add(responses.POST, URL, json=_ueb("Trymacs Feinschmecker"))
    assert ueberschrift("o7", "lecker", "Trymacs", ["a", "b"], GEHEIM) == "Trymacs Feinschmecker"
    assert len(responses.calls) == 1
    anfrage = json.loads(responses.calls[0].request.body)
    assert anfrage["model"] == "a"
    assert "Trymacs" in anfrage["messages"][0]["content"]


@responses.activate
def test_ueberschrift_naechstes_modell_bei_ungueltig():
    responses.add(responses.POST, URL, status=429, json={"error": "limit"})
    responses.add(responses.POST, URL, json=_ueb("arschcrafter"))
    responses.add(responses.POST, URL, json=_ueb("Kroko Grund"))
    assert ueberschrift("Arschcrafter", "", "Trymacs", ["a", "b", "c"], GEHEIM) == "Kroko Grund"
    assert len(responses.calls) == 3


@responses.activate
def test_ueberschrift_ohne_schluessel_rueckfall():
    assert ueberschrift("Flugschule mit Trymacs", "", "Trymacs", ["a"], None) == "Flugschule mit Trymacs"
    assert len(responses.calls) == 0


@responses.activate
def test_ueberschrift_zu_lang_verworfen():
    responses.add(responses.POST, URL, json=_ueb("Das ist viel zu lang für dich"))
    assert ueberschrift("o7", "", "Trymacs", ["a"], GEHEIM) is None


@responses.activate
def test_ueberschrift_loggt_keinen_text(caplog):
    responses.add(responses.POST, URL, body="kaputt " + GEHEIM)
    with caplog.at_level(logging.WARNING):
        assert ueberschrift("o7", "", "Trymacs", ["a"], GEHEIM) is None
    assert GEHEIM not in caplog.text
    assert "kaputt" not in caplog.text


@responses.activate
def test_ueberschrift_ein_oder_fuenf_woerter_ungueltig():
    responses.add(responses.POST, URL, json=_ueb("Kroko"))
    responses.add(responses.POST, URL, json=_ueb("Das ist ein langer Satz"))
    responses.add(responses.POST, URL, json=_ueb("Kroko Grund"))
    assert ueberschrift("o7", "", "Trymacs", ["a", "b", "c"], GEHEIM) == "Kroko Grund"
    assert len(responses.calls) == 3


class _Uhr:
    def __init__(self, schritt):
        self.t = 0.0
        self.schritt = schritt

    def __call__(self):
        jetzt = self.t
        self.t += self.schritt
        return jetzt


class _Sitzung:
    def __init__(self):
        self.timeouts = []

    def post(self, url, headers, json, timeout):
        self.timeouts.append(timeout)

        class Antwort:
            status_code = 429

        return Antwort()


def test_ueberschrift_frist_stoppt_weitere_modelle():
    # jede Uhrablesung vergeht 70 s: nach Ablauf der 120 s wird kein weiteres Modell gefragt
    sitzung = _Sitzung()
    erg = ueberschrift("Flugschule mit Trymacs", "", "Trymacs", ["a", "b", "c", "d"], GEHEIM,
                       session=sitzung, uhr=_Uhr(70.0))
    assert erg == "Flugschule mit Trymacs"
    assert len(sitzung.timeouts) == 1 and sitzung.timeouts[0] == 50.0


def test_ueberschrift_timeout_je_anfrage_hoechstens_zeitlimit():
    sitzung = _Sitzung()
    ueberschrift("o7", "", "Trymacs", ["a", "b"], GEHEIM, session=sitzung, uhr=_Uhr(0.0))
    from clips.sprachmodell import EINZEL_ZEITLIMIT_S, UEBERSCHRIFT_FRIST_S

    assert EINZEL_ZEITLIMIT_S == 90 and UEBERSCHRIFT_FRIST_S == 120
    assert sitzung.timeouts == [90, 90]
