import json

import pytest
import responses

from clips import tiktok, tokenablage

INIT = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
TOKEN = "https://open.tiktokapis.com/v2/oauth/token/"
UPLOAD = "https://upload.example/video123"


@responses.activate
def test_inbox_upload_ein_stueck(tmp_path):
    video = tmp_path / "c.mp4"
    video.write_bytes(b"x" * 1234)
    responses.post(INIT, json={
        "data": {"publish_id": "v_pub_1", "upload_url": UPLOAD},
        "error": {"code": "ok", "message": ""},
    })
    responses.put(UPLOAD, status=201)
    assert tiktok.inbox_upload("zugriff", video) == "v_pub_1"
    init, put = responses.calls[0].request, responses.calls[1].request
    assert init.headers["Authorization"] == "Bearer zugriff"
    assert json.loads(init.body) == {"source_info": {
        "source": "FILE_UPLOAD", "video_size": 1234, "chunk_size": 1234, "total_chunk_count": 1,
    }}
    assert put.headers["Content-Type"] == "video/mp4"
    assert put.headers["Content-Range"] == "bytes 0-1233/1234"
    assert put.body == b"x" * 1234


@responses.activate
def test_inbox_fehler(tmp_path):
    video = tmp_path / "c.mp4"
    video.write_bytes(b"x")
    responses.post(INIT, status=403, json={
        "data": {}, "error": {"code": "spam_risk_too_many_pending_share", "message": "zu viele"},
    })
    with pytest.raises(RuntimeError) as fehler:
        tiktok.inbox_upload("zugriff", video)
    assert "spam_risk_too_many_pending_share" in str(fehler.value)
    assert "zugriff" not in str(fehler.value)


@responses.activate
def test_erneuern_ok():
    responses.post(TOKEN, json={"access_token": "neu-a", "refresh_token": "neu-r"})
    paar = tiktok.erneuern("key", "secret", "alt-r")
    assert paar["access_token"] == "neu-a"
    body = responses.calls[0].request.body
    assert "grant_type=refresh_token" in body and "refresh_token=alt-r" in body


@responses.activate
def test_erneuern_ohne_token_im_fehler():
    responses.post(TOKEN, status=400, json={"error": "invalid_grant", "error_description": "abgelaufen"})
    with pytest.raises(RuntimeError) as fehler:
        tiktok.erneuern("key", "geheim", "mein-refresh-token")
    text = str(fehler.value)
    assert "mein-refresh-token" not in text and "geheim" not in text
    assert "invalid_grant" in text


def test_tokenablage_rundreise(tmp_path):
    from cryptography.fernet import Fernet, InvalidToken

    schluessel = Fernet.generate_key().decode()
    pfad = tmp_path / "token.enc"
    assert tokenablage.lesen(pfad, schluessel) is None
    daten = {"refresh_token": "r", "access_token": "a"}
    tokenablage.schreiben(daten, pfad, schluessel)
    assert b"refresh_token" not in pfad.read_bytes()
    assert tokenablage.lesen(pfad, schluessel) == daten
    with pytest.raises(InvalidToken):
        tokenablage.lesen(pfad, Fernet.generate_key().decode())
