import json
import subprocess

import pytest

from clips import youtube
from clips.youtube import YoutubeFehler


def _fake(stdout="", returncode=0, stderr="", aufrufe=None):
    def lauf(cmd, **kw):
        if aufrufe is not None:
            aufrufe.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)
    return lauf


def _info_json(**extra):
    d = {"id": "abc", "title": "T", "channel": "K", "upload_date": "20261201",
         "duration": 600, "view_count": 12345}
    d.update(extra)
    return json.dumps(d)


def test_info_liest_heatmap():
    j = _info_json(heatmap=[{"start_time": 0, "end_time": 8, "value": 0.5}])
    r = youtube.info("abc", lauf=_fake(j))
    assert r["heatmap"] == [(0.0, 8.0, 0.5)]
    assert r["hochgeladen"] == "2026-12-01"
    assert r["dauer"] == 600.0 and r["views"] == 12345
    assert r["titel"] == "T" and r["kanal"] == "K" and r["id"] == "abc"


def test_info_ohne_heatmap():
    assert youtube.info("abc", lauf=_fake(_info_json()))["heatmap"] == []


def test_abschnitt_kommando(tmp_path):
    aufrufe = []
    lauf = _fake(aufrufe=aufrufe)

    def lauf2(cmd, **kw):
        (tmp_path / "abc-12.50.mp4").write_bytes(b"x")
        return lauf(cmd, **kw)

    youtube.abschnitt_laden("abc", 12.5, 30.0, tmp_path / "abc-12.50.mp4", lauf=lauf2)
    cmd = aufrufe[0]
    assert "--download-sections" in cmd and "*12.50-30.00" in cmd
    assert "--force-keyframes-at-cuts" in cmd and "--js-runtimes" in cmd


def test_fehler_wirft():
    with pytest.raises(YoutubeFehler) as e:
        youtube.info("abc", lauf=_fake(returncode=1, stderr="x" * 1000))
    assert len(str(e.value)) < 400


def test_kanal_videos_ueberspringt_none():
    j = json.dumps({"entries": [
        {"id": "a", "title": "A", "duration": 100, "view_count": 5},
        None,
        {"id": "b", "title": "B", "duration": None, "view_count": None},
    ]})
    r = youtube.kanal_videos("https://www.youtube.com/@x/videos", lauf=_fake(j))
    assert [v["id"] for v in r] == ["a", "b"]
    assert r[0] == {"id": "a", "titel": "A", "dauer": 100.0, "views": 5}
