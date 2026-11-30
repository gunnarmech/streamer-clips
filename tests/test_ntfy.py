import json

import pytest
import responses

from clips.ntfy import senden


@responses.activate
def test_ntfy_json():
    responses.post("https://ntfy.sh", status=200)
    senden("geheimkanal", "Größe 🔥", "Text", klick="https://k", anhang="https://a", knopf=("Freigeben", "https://f"))
    body = json.loads(responses.calls[0].request.body)
    assert body["topic"] == "geheimkanal"
    assert body["title"] == "Größe 🔥"
    assert body["message"] == "Text"
    assert body["click"] == "https://k"
    assert body["attach"] == "https://a"
    assert body["actions"][0] == {
        "action": "http", "label": "Freigeben", "url": "https://f", "method": "POST", "clear": True,
    }


@responses.activate
def test_ntfy_ohne_knopf():
    responses.post("https://ntfy.sh", status=200)
    senden("k", "T", "M")
    body = json.loads(responses.calls[0].request.body)
    assert "actions" not in body
    assert "click" not in body
    assert "attach" not in body


@responses.activate
def test_ntfy_fehler_ohne_kanal():
    responses.post("https://ntfy.sh", status=500)
    with pytest.raises(RuntimeError) as fehler:
        senden("geheimkanal", "T", "M")
    assert "geheimkanal" not in str(fehler.value)
