import json

import pytest

from clips.moment import GRUPPE, LEITPLANKE_S, Bewertung, bewerten, pruefen, transkript_mit_zeiten
from clips.untertitel import Wort

GEHEIM = "sk-or-GEHEIM123"


@pytest.fixture
def gueltig() -> dict:
    return {
        "punkte": 8, "verstaendlich": True, "worum": "Max stürzt vom Roller",
        "kurztitel": "Man bremst nicht", "kategorie": "fails",
        "kontext_start": 7.5, "moment": 10.0, "reaktion_ende": 13.0, "begruendung": "",
    }


class _Antwort:
    def __init__(self, status: int, inhalt: str | None):
        self.status_code = status
        self._inhalt = inhalt

    def iter_content(self, chunk_size=None):
        yield json.dumps({"choices": [{"message": {"content": self._inhalt}}]}).encode()

    def close(self):
        pass


class FakeHttp:
    """Beantwortet Anfragen der Reihe nach; None als Eintrag heisst HTTP 500."""

    def __init__(self, antworten: list[str | None]):
        self.antworten = list(antworten)
        self.aufrufe: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None, stream=False):
        self.aufrufe.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        inhalt = self.antworten.pop(0) if self.antworten else None
        return _Antwort(500, None) if inhalt is None else _Antwort(200, inhalt)

    def prompt(self, i: int) -> str:
        return self.aufrufe[i]["json"]["messages"][0]["content"]


@pytest.fixture
def fake_http():
    return FakeHttp


def _clip(id_="c1", titel="nooreax unfall", dauer=21.0):
    return {
        "id": id_, "titel": titel, "dauer": dauer, "spitzen": [11.5, 14.0],
        "woerter": [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0), Wort("falsch.", 8.1, 8.4)],
    }


def test_konstanten():
    assert GRUPPE == 5
    assert LEITPLANKE_S == 6.0


def test_pruefen_gueltig(gueltig):
    b = pruefen(gueltig, 21.0, "nooreax unfall")
    assert b == Bewertung(8, True, "Max stürzt vom Roller", "Man bremst nicht", "fails", 7.5, 10.0, 13.0, "")


@pytest.mark.parametrize("aenderung", [
    {"kontext_start": 11.0},
    {"reaktion_ende": 25.0},
    {"moment": "zehn"},
    {"moment": "10,0"},
    {"moment": True},
    {"punkte": 11}, {"punkte": 0}, {"punkte": "8"}, {"punkte": True},
    {"verstaendlich": "ja"},
    {"kurztitel": "nooreax unfall"},
    {"kurztitel": "Nooreax Unfall"},
    {"kurztitel": "Ein viel zu langer Kurztitel hier"},
    {"kurztitel": "Allein"},
    {"kurztitel": ""},
])
def test_pruefen_ungueltig(gueltig, aenderung):
    gueltig.update(aenderung)
    assert pruefen(gueltig, 21.0, "nooreax unfall") is None


@pytest.mark.parametrize("aenderung", [
    {"kurztitel": ""}, {"kurztitel": "Allein"}, {"kurztitel": 5}, {"kurztitel": "nooreax unfall"},
    {"worum": None}, {"punkte": 99}, {"verstaendlich": "ja"},
])
def test_pruefen_nur_zeiten_verlangt_keinen_brauchbaren_kurztitel(gueltig, aenderung):
    gueltig.update(aenderung)
    b = pruefen(gueltig, 21.0, "nooreax unfall", nur_zeiten=True)
    assert b is not None
    assert (b.kontext_start, b.moment, b.reaktion_ende) == (7.5, 10.0, 13.0)


def test_pruefen_nur_zeiten_prueft_zeiten_und_leitplanke(gueltig):
    assert pruefen({**gueltig, "kontext_start": 11.0}, 21.0, "t", nur_zeiten=True) is None
    assert pruefen({**gueltig, "reaktion_ende": 25.0}, 21.0, "t", nur_zeiten=True) is None
    b = pruefen({**gueltig, "kontext_start": 1.0, "kurztitel": ""}, 21.0, "t", nur_zeiten=True)
    assert b.kontext_start == 10.0 - LEITPLANKE_S


def test_bewerten_reicht_nur_zeiten_durch(fake_http, gueltig):
    gueltig["kurztitel"] = ""
    http = fake_http([json.dumps({"c1": gueltig})])
    assert bewerten([_clip()], ["m1:free"], GEHEIM, session=http) == {}
    http = fake_http([json.dumps({"c1": gueltig})])
    erg = bewerten([_clip()], ["m1:free"], GEHEIM, session=http, nur_zeiten=True)
    assert erg["c1"].moment == 10.0


def test_prompt_begrenzt_kurztitel_auf_32_zeichen(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http)
    assert "höchstens 32 Zeichen" in http.prompt(0)


def test_pruefen_kein_dict():
    assert pruefen("text", 21.0, "t") is None
    assert pruefen(None, 21.0, "t") is None


def test_leitplanke_ohne_begruendung(gueltig):
    gueltig.update(kontext_start=0.0, moment=10.0, begruendung="")
    assert pruefen(gueltig, 21.0, "t").kontext_start == 4.0


def test_leitplanke_mit_begruendung_bleibt(gueltig):
    gueltig.update(kontext_start=0.0, moment=10.0, begruendung="Anlauf wird erzählt")
    assert pruefen(gueltig, 21.0, "t").kontext_start == 0.0


def test_unbekannte_kategorie_wird_none(gueltig):
    gueltig["kategorie"] = "mystery"
    assert pruefen(gueltig, 21.0, "t").kategorie is None


def test_transkript_mit_zeiten_bricht_an_satzende_und_pause():
    w = [Wort("Ja,", 5.2, 5.4), Wort("ja.", 5.5, 5.7), Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    assert transkript_mit_zeiten(w) == "[5.2] Ja, ja.\n[7.5] Wir sind"


def test_transkript_mit_zeiten_bricht_bei_pause_ohne_satzende():
    w = [Wort("und", 1.0, 1.2), Wort("dann", 2.5, 2.7)]
    assert transkript_mit_zeiten(w) == "[1.0] und\n[2.5] dann"


def test_transkript_mit_zeiten_kuerzt_an_zeilengrenze():
    w = [Wort("eins.", 0.0, 0.5), Wort("zwei.", 1.0, 1.5), Wort("drei.", 2.0, 2.5)]
    assert transkript_mit_zeiten(w, max_zeichen=23) == "[0.0] eins.\n[1.0] zwei."


def test_bewerten_ohne_schluessel_none():
    assert bewerten([_clip()], ["m:free"], None) is None


def test_bewerten_kette_naechstes_modell_bei_kaputtem_json(fake_http, gueltig):
    http = fake_http(["Tut mir leid, kein JSON.", json.dumps({"c1": gueltig})])
    erg = bewerten([_clip()], ["m1:free", "m2:free"], GEHEIM, session=http)
    assert erg["c1"].kurztitel == "Man bremst nicht"
    assert [a["json"]["model"] for a in http.aufrufe] == ["m1:free", "m2:free"]
    assert http.aufrufe[0]["headers"]["Authorization"] == f"Bearer {GEHEIM}"


def test_bewerten_alle_modelle_kaputt_none(fake_http):
    http = fake_http(["kein json", None])
    assert bewerten([_clip()], ["m1:free", "m2:free"], GEHEIM, session=http) is None


def test_bewerten_ungueltiger_clip_fehlt(fake_http, gueltig):
    kaputt = dict(gueltig, moment="zehn")
    http = fake_http([json.dumps({"c1": gueltig, "c2": kaputt})])
    erg = bewerten([_clip("c1"), _clip("c2")], ["m1:free"], GEHEIM, session=http)
    assert set(erg) == {"c1"}


def test_bewerten_gruppen_zu_fuenft(fake_http, gueltig):
    clips = [_clip(f"c{i}") for i in range(7)]
    erste = json.dumps({f"c{i}": gueltig for i in range(5)})
    http = fake_http([erste, None])
    erg = bewerten(clips, ["m1:free"], GEHEIM, session=http)
    assert len(http.aufrufe) == 2
    assert set(erg) == {f"c{i}" for i in range(5)}


def test_bewerten_zweite_gruppe_probiert_alle_modelle(fake_http, gueltig):
    clips = [_clip(f"c{i}") for i in range(6)]
    erste = json.dumps({f"c{i}": gueltig for i in range(5)})
    zweite = json.dumps({"c5": gueltig})
    http = fake_http([erste, None, zweite])
    erg = bewerten(clips, ["m1:free", "m2:free"], GEHEIM, session=http)
    assert set(erg) == {f"c{i}" for i in range(6)}


def test_prompt_enthaelt_zeiten_spitzen_und_beispiele(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http, name="Trymacs")
    prompt = http.prompt(0)
    assert "[7.5]" in prompt
    assert "11.5" in prompt and "14.0" in prompt
    assert "Man bremst nicht" in prompt
    assert "Mew" in prompt
    assert "Trymacs" in prompt
    assert "nooreax unfall" in prompt
    assert GEHEIM not in prompt


def test_frist_abgelaufen_none(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    zeiten = iter([0.0, 100.0, 100.0])
    erg = bewerten([_clip()], ["m1:free"], GEHEIM, session=http, frist_s=10.0, uhr=lambda: next(zeiten))
    assert erg is None
    assert http.aufrufe == []


def test_timeout_wird_auf_rest_der_frist_begrenzt(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    zeiten = iter([0.0, 5.0, 5.0])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http, frist_s=20.0, uhr=lambda: next(zeiten))
    assert http.aufrufe[0]["timeout"] == 15.0


def test_timeout_ohne_fristdruck_ist_volles_zeitlimit(fake_http, gueltig):
    from clips.moment import MOMENT_ZEITLIMIT_S

    http = fake_http([json.dumps({"c1": gueltig})])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http, frist_s=120.0, uhr=lambda: 0.0)
    assert MOMENT_ZEITLIMIT_S == 110
    assert http.aufrufe[0]["timeout"] == 110


def test_log_enthaelt_keine_antwort_und_keinen_schluessel(fake_http, caplog):
    http = fake_http(["geheimer Antworttext"])
    with caplog.at_level("DEBUG"):
        bewerten([_clip()], ["m1:free"], GEHEIM, session=http)
    assert GEHEIM not in caplog.text
    assert "geheimer Antworttext" not in caplog.text


def test_prompt_twitch_bleibt_wie_bisher(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http, name="Trymacs")
    prompt = http.prompt(0)
    assert "Twitch-Titel: nooreax unfall" in prompt
    assert "Du bewertest Twitch-Clips" in prompt
    assert "nicht der Twitch-Titel" in prompt


def test_prompt_youtube_ist_neutral(fake_http, gueltig):
    http = fake_http([json.dumps({"c1": gueltig})])
    bewerten([_clip()], ["m1:free"], GEHEIM, session=http, name="Trymacs", quelle="youtube")
    prompt = http.prompt(0)
    assert "Twitch" not in prompt
    assert "Videotitel: nooreax unfall" in prompt
    assert "YouTube" in prompt


class _Folge:
    """Antwortet der Reihe nach mit (Status, Inhalt)."""

    def __init__(self, *antworten):
        self.antworten = list(antworten)
        self.aufrufe = 0

    def post(self, url, headers=None, json=None, timeout=None, stream=False):
        self.aufrufe += 1
        status, inhalt = self.antworten.pop(0)
        return _Antwort(status, inhalt)


def test_bewerten_wiederholt_bei_503_nach_pause(gueltig):
    http = _Folge((503, None), (200, json.dumps({"c1": gueltig})))
    pausen = []
    erg = bewerten([_clip()], ["m1:free"], GEHEIM, session=http, pause_s=20.0, schlafen=pausen.append)
    assert set(erg) == {"c1"} and pausen == [20.0] and http.aufrufe == 2


def test_bewerten_wiederholt_nicht_ohne_zeit_in_der_frist(gueltig):
    http = _Folge((429, None), (200, json.dumps({"c1": gueltig})))
    pausen = []
    erg = bewerten([_clip()], ["m1:free"], GEHEIM, session=http, frist_s=30.0, uhr=lambda: 0.0,
                   pause_s=20.0, schlafen=pausen.append)
    assert erg is None and pausen == [] and http.aufrufe == 1
