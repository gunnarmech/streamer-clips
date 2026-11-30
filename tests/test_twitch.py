from datetime import datetime, timezone

import responses

from clips.twitch import Twitch

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
HELIX = "https://api.twitch.tv/helix"
START = datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)
ENDE = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)


def _token():
    responses.add(responses.POST, TOKEN_URL, json={"access_token": "tok", "expires_in": 3600})


def _clip(i):
    return {
        "id": f"c{i}",
        "url": f"https://clips.twitch.tv/c{i}",
        "broadcaster_name": "Trymacs",
        "title": f"Clip {i}",
        "view_count": 10 + i,
        "created_at": "2026-11-29T12:00:00Z",
        "duration": 30.5,
        "video_id": "",
        "vod_offset": None,
        "thumbnail_url": f"https://t/{i}.jpg",
    }


@responses.activate
def test_clips_mappt_felder():
    _token()
    responses.add(responses.GET, f"{HELIX}/clips", json={"data": [_clip(1)], "pagination": {}})
    ergebnis = Twitch("id", "secret").clips("42", "trymacs", START, ENDE)
    assert len(ergebnis) == 1
    clip = ergebnis[0]
    assert clip.vod_offset is None
    assert clip.video_id is None
    assert clip.created_at.tzinfo is not None
    assert clip.broadcaster_login == "trymacs"
    assert clip.view_count == 11
    params = responses.calls[1].request.params
    assert params["broadcaster_id"] == "42"
    assert params["started_at"] == "2026-11-29T00:00:00Z"
    assert params["ended_at"] == "2026-11-30T00:00:00Z"
    assert params["first"] == "100"


@responses.activate
def test_clips_folgt_cursor():
    _token()
    responses.add(
        responses.GET, f"{HELIX}/clips",
        json={"data": [_clip(i) for i in range(100)], "pagination": {"cursor": "abc"}},
    )
    responses.add(
        responses.GET, f"{HELIX}/clips",
        json={"data": [_clip(i) for i in range(100, 200)], "pagination": {"cursor": "def"}},
    )
    ergebnis = Twitch("id", "secret").clips("42", "trymacs", START, ENDE, limit=150)
    assert len(ergebnis) == 150
    clip_calls = [c for c in responses.calls if c.request.url.startswith(f"{HELIX}/clips")]
    assert len(clip_calls) == 2
    assert "after" not in clip_calls[0].request.params
    assert clip_calls[1].request.params["after"] == "abc"


@responses.activate
def test_is_live():
    _token()
    responses.add(responses.GET, f"{HELIX}/streams", json={"data": []})
    responses.add(responses.GET, f"{HELIX}/streams", json={"data": [{"id": "1"}]})
    twitch = Twitch("id", "secret")
    assert twitch.is_live("trymacs") is False
    assert twitch.is_live("trymacs") is True


@responses.activate
def test_user_id():
    _token()
    responses.add(responses.GET, f"{HELIX}/users", json={"data": [{"id": "42"}]})
    assert Twitch("id", "secret").user_id("trymacs") == "42"


@responses.activate
def test_token_wird_bei_401_erneuert():
    _token()
    _token()
    responses.add(responses.GET, f"{HELIX}/streams", status=401, json={"message": "Unauthorized"})
    responses.add(responses.GET, f"{HELIX}/streams", json={"data": [{"id": "1"}]})
    assert Twitch("id", "secret").is_live("trymacs") is True
    token_calls = [c for c in responses.calls if c.request.url.startswith(TOKEN_URL)]
    assert len(token_calls) == 2
