import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from clips.speicher import aufraeumen, hochladen


def _antwort(out="", code=0):
    return subprocess.CompletedProcess([], code, stdout=out, stderr="")


def test_aufraeumen():
    jetzt = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    assets = [
        {"id": 1, "name": "alt.mp4", "created_at": "2026-11-20T10:00:00Z"},
        {"id": 2, "name": "neu.mp4", "created_at": "2026-11-29T10:00:00Z"},
    ]
    aufrufe = []

    def fake(cmd, **kw):
        aufrufe.append(cmd)
        if "DELETE" in cmd:
            return _antwort()
        return _antwort(json.dumps({"assets": assets}))

    with patch("clips.speicher.subprocess.run", side_effect=fake):
        assert aufraeumen("o/r", tage=4, jetzt=jetzt) == ["alt.mp4"]
    loeschen = [c for c in aufrufe if "DELETE" in c]
    assert len(loeschen) == 1
    assert loeschen[0][-1] == "repos/o/r/releases/assets/1"


def test_hochladen_url_und_release_anlegen():
    aufrufe = []

    def fake(cmd, **kw):
        aufrufe.append(cmd)
        if cmd[:3] == ["gh", "release", "upload"] and len([c for c in aufrufe if c[:3] == cmd[:3]]) == 1:
            return _antwort("", 1)
        return _antwort()

    with patch("clips.speicher.subprocess.run", side_effect=fake):
        url = hochladen(Path("x/mein clip.mp4"), "o/r")
    assert url == "https://github.com/o/r/releases/download/clips/mein%20clip.mp4"
    assert any(c[:3] == ["gh", "release", "create"] for c in aufrufe)
    assert sum(1 for c in aufrufe if c[:3] == ["gh", "release", "upload"]) == 2
