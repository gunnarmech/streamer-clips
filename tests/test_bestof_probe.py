import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import bestof_probe  # noqa: E402
from clips import speicher  # noqa: E402


def _kandidat(i: int) -> dict:
    return {"id": f"yt-V-{i}", "kurztitel": f"Moment {i}", "offset": 60.0 * i, "dauer": 15.0,
            "heat": 0.1 * i, "punkte": 7}


def test_lokal_hochladen_kopiert_in_zielordner(tmp_path, monkeypatch):
    monkeypatch.setattr(speicher, "hochladen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Upload")))
    quelle = tmp_path / "q"
    quelle.mkdir()
    (quelle / "a.mp4").write_bytes(b"v")
    (quelle / "a.jpg").write_bytes(b"b")
    hoch = bestof_probe.lokal_hochladen(tmp_path / "ziel")
    assert Path(hoch(quelle / "a.mp4", "r")) == tmp_path / "ziel" / "abschnitte" / "a.mp4"
    assert Path(hoch(quelle / "a.jpg", "r")) == tmp_path / "ziel" / "standbilder" / "a.jpg"
    assert (tmp_path / "ziel" / "abschnitte" / "a.mp4").read_bytes() == b"v"


def test_lokal_lader_kopiert(tmp_path):
    (tmp_path / "x.mp4").write_bytes(b"abc")
    bestof_probe.lokal_lader(str(tmp_path / "x.mp4"), tmp_path / "y.mp4")
    assert (tmp_path / "y.mp4").read_bytes() == b"abc"


def test_bericht_enthaelt_titel_plaetze_laufzeit_dauer():
    text = bestof_probe.bericht("Top 5 Trymacs Momente", [_kandidat(i) for i in range(1, 6)], 72.4, 130.0)
    for erwartet in ("Top 5 Trymacs Momente", "Platz 5: Moment 1", "Platz 1: Moment 5",
                     "Segment 05:00", "Heat 0.500", "Punkte 7", "72.4 s", "130 s"):
        assert erwartet in text


def test_probe_laeuft_ohne_upload_und_baut_kontaktbogen(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(speicher, "hochladen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Upload")))
    monkeypatch.setattr(bestof_probe, "_ffmpeg_auf_pfad", lambda ordner: "ffmpeg")
    segs = [{"id": f"yt-V-{i}", "start": 60.0 * i, "ende": 60.0 * i + 15.0, "heat": 0.1 * i,
             "text": f"wort{i}", "woerter": [], "verwendet": False} for i in range(1, 7)]
    angefragt = []

    def analysieren(seg, vid):
        angefragt.append(seg["id"])
        return {"layout": {"art": "vollbild", "gesichter": [], "spannen": []},
                "thumbnail_url": "t", "asset_url": "a"}

    def rendern(teile, titel, mp4):
        assert [t.platz for t in teile] == [5, 4, 3, 2, 1]
        Path(mp4).write_bytes(b"mp4")
        return 75.0

    gebaut = []
    rc = bestof_probe.probe(
        "V", "Trymacs", tmp_path / "ziel",
        zerlegen=lambda v, login, ordner, jetzt: {"titel": "Best of", "segmente": segs},
        analysieren=analysieren, bewerten=lambda clips: None, titel_fn=lambda t, n: None,
        rendern=rendern,
        teile_bauen=lambda auswahl, r: [type("T", (), {"platz": p})() for p in (5, 4, 3, 2, 1)],
        kontakt=lambda mp4, ziel: gebaut.append((mp4, ziel)) or ziel / "bogen.png",
    )
    ausgabe = capsys.readouterr().out
    assert rc == 0 and angefragt
    assert "Top 5 Trymacs Momente" in ausgabe
    assert str(tmp_path / "ziel" / "ranking-V.mp4") in ausgabe and "bogen.png" in ausgabe
    assert gebaut == [(tmp_path / "ziel" / "ranking-V.mp4", tmp_path / "ziel")]
    assert not (tmp_path / "ziel" / "arbeit").exists()


def test_probe_zu_wenig_segmente_exit_1(tmp_path, monkeypatch):
    monkeypatch.setattr(bestof_probe, "_ffmpeg_auf_pfad", lambda ordner: "ffmpeg")
    rc = bestof_probe.probe(
        "V", "Trymacs", tmp_path,
        zerlegen=lambda *a: {"titel": "x", "segmente": []},
        analysieren=lambda s, v: None, bewerten=lambda c: None, titel_fn=lambda t, n: None,
    )
    assert rc == 1
