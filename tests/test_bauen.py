import subprocess
from datetime import datetime, timezone

import pytest

from clips import bauen
from clips.modell import Clip

CLIP = Clip("abc", "https://clips.twitch.tv/abc", "trymacs", "T", 1,
            datetime(2026, 11, 30, tzinfo=timezone.utc), 30.0, None, None, "")


def test_laden_ruft_yt_dlp_mit_format(monkeypatch, tmp_path):
    aufrufe = []

    def fake_run(cmd, **kw):
        aufrufe.append(cmd)
        (tmp_path / "abc-roh.mp4").write_bytes(b"x")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(bauen.subprocess, "run", fake_run)
    assert bauen.laden(CLIP, tmp_path) == tmp_path / "abc-roh.mp4"
    cmd = aufrufe[0]
    assert "best[ext=mp4]/best" in cmd and "https://clips.twitch.tv/abc" in cmd


def test_laden_fehler(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bauen.subprocess, "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "HTTP 404"),
    )
    with pytest.raises(bauen.DownloadFehler):
        bauen.laden(CLIP, tmp_path)
