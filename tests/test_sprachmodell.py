import pytest
import json
import logging

import responses

from clips.sprachmodell import (
    KATEGORIEN,
    _anfrage_prompt,
    ueberschrift,
    ueberschrift_rueckfall,
)

URL = "https://openrouter.ai/api/v1/chat/completions"
GEHEIM = "sk-or-GEHEIM123"


def _antwort(inhalt: str) -> dict:
    return {"choices": [{"message": {"content": inhalt}}]}


def test_konstanten():
    assert set(KATEGORIEN) == {"rage", "lost", "lachflash", "fails"}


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

    def post(self, url, headers, json, timeout, stream=False):
        self.timeouts.append(timeout)

        class Antwort:
            status_code = 429

            def close(self):
                pass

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

    assert EINZEL_ZEITLIMIT_S == 110 and UEBERSCHRIFT_FRIST_S == 120
    assert sitzung.timeouts == [110, 110]


class _LahmeAntwort:
    """Sendet Leerraum als Keepalive und die Nutzdaten erst spaet (wie OpenRouter bei langsamen Modellen)."""

    status_code = 200

    def __init__(self, uhr, stuecke):
        self.uhr = uhr
        self.stuecke = stuecke
        self.geschlossen = False
        self.gelesen = 0

    def iter_content(self, chunk_size=None):
        for sekunden, stueck in self.stuecke:
            self.uhr.t += sekunden
            self.gelesen += 1
            yield stueck

    def close(self):
        self.geschlossen = True


class _LahmeSitzung:
    def __init__(self, antwort):
        self.antwort = antwort
        self.kwargs = None

    def post(self, url, **kwargs):
        self.kwargs = kwargs
        return self.antwort


def test_anfrage_harte_frist_trotz_keepalive(caplog):
    uhr = _Uhr(0.0)
    inhalt = json.dumps(_antwort(json.dumps({"x": 1}))).encode()
    antwort = _LahmeAntwort(uhr, [(10.0, b" "), (30.0, b" "), (30.0, inhalt)])
    sitzung = _LahmeSitzung(antwort)
    with caplog.at_level(logging.WARNING):
        assert _anfrage_prompt("m", "p", GEHEIM, sitzung, 20.0, uhr=uhr) is None
    assert antwort.geschlossen
    assert antwort.gelesen == 2  # nach dem zweiten Stueck (40 s > 20 s) abgebrochen
    assert sitzung.kwargs["stream"] is True and sitzung.kwargs["timeout"] == 20.0
    assert GEHEIM not in caplog.text


def test_anfrage_antwort_innerhalb_der_frist_wird_gelesen():
    uhr = _Uhr(0.0)
    inhalt = json.dumps(_antwort(json.dumps({"x": 1}))).encode()
    antwort = _LahmeAntwort(uhr, [(1.0, b"  "), (1.0, inhalt[:10]), (1.0, inhalt[10:])])
    assert _anfrage_prompt("m", "p", GEHEIM, _LahmeSitzung(antwort), 20.0, uhr=uhr) == {"x": 1}
    assert antwort.geschlossen


def _bt(modell_antwort, schluessel="k"):
    import responses as r
    from clips.sprachmodell import bestof_titel
    with r.RequestsMock() as m:
        m.add(r.POST, URL, json=_antwort(modell_antwort))
        return bestof_titel("Best of Trymacs", "Trymacs", ["m1"], schluessel)


def test_bestof_titel_gueltig():
    assert _bt(json.dumps({"titel": "Top 5 Trymacs Ausraster"})) == "Top 5 Trymacs Ausraster"


def test_bestof_titel_ungueltig_none():
    assert _bt(json.dumps({"titel": "Die besten Momente"})) is None
    assert _bt(json.dumps({"titel": "Top 5 Trymacs " + "x" * 60})) is None


def test_bestof_titel_ohne_schluessel_none():
    from clips.sprachmodell import bestof_titel
    assert bestof_titel("t", "Trymacs", ["m1"], None) is None


class _Folge:
    """Antwortet der Reihe nach mit (Status, Inhalt)."""

    def __init__(self, *antworten):
        self.antworten = list(antworten)
        self.aufrufe = 0

    def post(self, url, headers=None, json=None, timeout=None, stream=False):
        self.aufrufe += 1
        status, inhalt = self.antworten.pop(0)

        class Antwort:
            status_code = status

            def iter_content(self, chunk_size=None):
                import json as _j

                yield _j.dumps({"choices": [{"message": {"content": inhalt}}]}).encode()

            def close(self):
                pass

        return Antwort()


@pytest.mark.parametrize("status", [429, 503])
def test_anfrage_wiederholt_einmal_nach_pause(status):
    http = _Folge((status, ""), (200, '{"a": 1}'))
    pausen = []
    erg = _anfrage_prompt("m", "p", GEHEIM, http, 30.0, pause_s=20.0, schlafen=pausen.append)
    assert erg == {"a": 1} and http.aufrufe == 2 and pausen == [20.0]


def test_anfrage_wiederholt_nur_einmal():
    http = _Folge((503, ""), (503, ""), (200, '{"a": 1}'))
    pausen = []
    assert _anfrage_prompt("m", "p", GEHEIM, http, 30.0, pause_s=20.0, schlafen=pausen.append) is None
    assert http.aufrufe == 2 and pausen == [20.0]


def test_anfrage_ohne_pause_wiederholt_nicht():
    http = _Folge((503, ""), (200, '{"a": 1}'))
    assert _anfrage_prompt("m", "p", GEHEIM, http, 30.0) is None
    assert http.aufrufe == 1


def test_anfrage_wiederholt_nicht_bei_anderem_fehler():
    http = _Folge((500, ""), (200, '{"a": 1}'))
    pausen = []
    assert _anfrage_prompt("m", "p", GEHEIM, http, 30.0, pause_s=20.0, schlafen=pausen.append) is None
    assert http.aufrufe == 1 and pausen == []
