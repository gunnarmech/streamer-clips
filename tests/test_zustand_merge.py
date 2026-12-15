import subprocess
import sys
from pathlib import Path

from clips import zustand
from clips.zustand import Zustand
from clips.zustand_merge import ordner_zusammenfuehren, zusammenfuehren


def clip(status, **extra):
    return {"status": status, "titel": "T", **extra}


def test_clips_vorrang_und_gleichstand_eigener():
    eigen = Zustand(clips={
        "a": clip("gemeldet", wer="eigen"),
        "b": clip("hochgeladen"),
        "c": clip("gemeldet", wer="eigen"),
        "d": clip("fehler"),
        "nur_eigen": clip("gemeldet"),
    })
    fremd = Zustand(clips={
        "a": clip("hochgeladen", wer="fremd"),
        "b": clip("gemeldet"),
        "c": clip("gemeldet", wer="fremd"),
        "d": clip("gemeldet"),
        "e": clip("verarbeitung"),
        "f": clip("fehler"),
    })
    z = zusammenfuehren(eigen, fremd)
    assert {k: v["status"] for k, v in z.clips.items()} == {
        "a": "hochgeladen", "b": "hochgeladen", "c": "gemeldet", "d": "gemeldet",
        "e": "verarbeitung", "f": "fehler", "nur_eigen": "gemeldet",
    }
    assert z.clips["a"]["wer"] == "fremd"
    assert z.clips["c"]["wer"] == "eigen"


def test_verarbeitung_zwischen_hochgeladen_und_gemeldet():
    z = zusammenfuehren(
        Zustand(clips={"x": clip("gemeldet"), "y": clip("verarbeitung")}),
        Zustand(clips={"x": clip("verarbeitung"), "y": clip("hochgeladen")}),
    )
    assert z.clips["x"]["status"] == "verarbeitung"
    assert z.clips["y"]["status"] == "hochgeladen"


def test_zaehler_und_zeiten():
    eigen = Zustand(
        live_zuletzt={"a": "2026-11-30T10:00:00+00:00", "nur_e": "2026-11-30T09:00:00+00:00"},
        meldungen={"a|2026-11-30": 3, "b|2026-11-30": 1},
        archiv_bis={"a": "2026-11-28T00:00:00+00:00", "c": "2026-11-20T00:00:00+00:00"},
    )
    fremd = Zustand(
        live_zuletzt={"a": "2026-11-30T11:00:00+00:00", "nur_f": "2026-11-30T08:00:00+00:00"},
        meldungen={"a|2026-11-30": 2, "b|2026-11-30": 4},
        archiv_bis={"a": "2026-11-27T00:00:00+00:00", "d": "2026-11-25T00:00:00+00:00"},
    )
    z = zusammenfuehren(eigen, fremd)
    assert z.live_zuletzt == {
        "a": "2026-11-30T11:00:00+00:00", "nur_e": "2026-11-30T09:00:00+00:00",
        "nur_f": "2026-11-30T08:00:00+00:00",
    }
    assert z.meldungen == {"a|2026-11-30": 3, "b|2026-11-30": 4}
    assert z.archiv_bis == {
        "a": "2026-11-27T00:00:00+00:00", "c": "2026-11-20T00:00:00+00:00",
        "d": "2026-11-25T00:00:00+00:00",
    }


def test_uploads_sortierte_vereinigung_ohne_duplikate():
    z = zusammenfuehren(
        Zustand(uploads=["2026-11-30T12:00:00+00:00", "2026-11-30T10:00:00+00:00"]),
        Zustand(uploads=["2026-11-30T10:00:00+00:00", "2026-11-30T11:00:00+00:00"]),
    )
    assert z.uploads == [
        "2026-11-30T10:00:00+00:00", "2026-11-30T11:00:00+00:00", "2026-11-30T12:00:00+00:00",
    ]


def ordner(pfad: Path, z: Zustand, token=None, marker=None) -> Path:
    zustand.speichern(z, pfad)
    if token:
        (pfad / "token.enc").write_bytes(token)
    for name in marker or []:
        (pfad / "freigaben").mkdir(exist_ok=True)
        (pfad / "freigaben" / name).write_text("2026-11-30T10:00:00Z", encoding="utf-8")
    return pfad


def test_ordner_token_eigener_gewinnt_und_marker_regeln(tmp_path):
    eigen = ordner(
        tmp_path / "e",
        Zustand(clips={"a": clip("hochgeladen"), "b": clip("gemeldet"), "c": clip("gemeldet")}),
        token=b"eigen", marker=["c"],
    )
    fremd = ordner(
        tmp_path / "f",
        Zustand(clips={"a": clip("gemeldet"), "b": clip("gemeldet"), "c": clip("gemeldet")}),
        token=b"fremd", marker=["a", "b"],
    )
    ordner_zusammenfuehren(eigen, fremd)
    assert (eigen / "token.enc").read_bytes() == b"eigen"
    # a ist hochgeladen: der Marker bleibt geloescht; b (neu vom Worker) und c bleiben
    assert sorted(p.name for p in (eigen / "freigaben").iterdir()) == ["b", "c"]
    assert zustand.laden(eigen).clips["a"]["status"] == "hochgeladen"


def test_ordner_token_vom_fremden_wenn_eigener_fehlt(tmp_path):
    eigen = ordner(tmp_path / "e", Zustand())
    fremd = ordner(tmp_path / "f", Zustand(), token=b"fremd")
    ordner_zusammenfuehren(eigen, fremd)
    assert (eigen / "token.enc").read_bytes() == b"fremd"


def test_ordner_ohne_freigaben_bleibt_ohne_ordner(tmp_path):
    eigen = ordner(tmp_path / "e", Zustand(clips={"a": clip("gemeldet")}))
    fremd = ordner(tmp_path / "f", Zustand())
    ordner_zusammenfuehren(eigen, fremd)
    assert not (eigen / "freigaben").exists()


def test_einstieg_per_modul(tmp_path):
    eigen = ordner(tmp_path / "e", Zustand(meldungen={"a|d": 1}))
    fremd = ordner(tmp_path / "f", Zustand(meldungen={"a|d": 5}))
    projekt = Path(__file__).resolve().parent.parent
    r = subprocess.run(
        [sys.executable, "-m", "clips.zustand_merge", str(eigen), str(fremd)],
        cwd=projekt, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert zustand.laden(eigen).meldungen == {"a|d": 5}


def test_ranking_hoeherer_status_gewinnt():
    def r(status, wer):
        return {"status": status, "wer": wer}

    eigen = Zustand(rankings={
        "a": r("vorgeschlagen", "eigen"),
        "b": r("fertig", "eigen"),
        "c": r("rendern", "eigen"),
        "d": r("fehler", "eigen"),
        "nur_eigen": r("vorgeschlagen", "eigen"),
    })
    fremd = Zustand(rankings={
        "a": r("rendern", "fremd"),
        "b": r("rendern", "fremd"),
        "c": r("rendern", "fremd"),
        "d": r("vorgeschlagen", "fremd"),
        "nur_fremd": r("fehler", "fremd"),
    })
    z = zusammenfuehren(eigen, fremd)
    assert {k: (v["status"], v["wer"]) for k, v in z.rankings.items()} == {
        "a": ("rendern", "fremd"), "b": ("fertig", "eigen"), "c": ("rendern", "eigen"),
        "d": ("vorgeschlagen", "fremd"), "nur_eigen": ("vorgeschlagen", "eigen"),
        "nur_fremd": ("fehler", "fremd"),
    }


def test_verworfen_schlaegt_jeden_status_in_beide_richtungen():
    def r(status, wer):
        return {"status": status, "wer": wer}

    aktiv = ("fertig", "rendern", "vorgeschlagen", "gemeldet", "hochgeladen", "verarbeitung")
    for status in aktiv:
        for eigen_status, fremd_status in (("verworfen", status), (status, "verworfen")):
            z = zusammenfuehren(
                Zustand(clips={"c": r(eigen_status, "eigen")}, rankings={"k": r(eigen_status, "eigen")}),
                Zustand(clips={"c": r(fremd_status, "fremd")}, rankings={"k": r(fremd_status, "fremd")}),
            )
            assert z.clips["c"]["status"] == "verworfen", (eigen_status, fremd_status)
            assert z.rankings["k"]["status"] == "verworfen", (eigen_status, fremd_status)


def _bo(status, segmente, **extra):
    return {"titel": "T", "status": status, "segmente": segmente, **extra}


def _seg(sid, verwendet=False):
    return {"id": sid, "start": 0.0, "ende": 5.0, "heat": 0.5, "text": "x", "woerter": [], "verwendet": verwendet}


def test_merge_status_hoeher_gewinnt():
    eigen = Zustand(bestof={
        "a": _bo("offen", [_seg("s1")], wer="eigen"),
        "b": _bo("verwendet", [_seg("s1")], wer="eigen"),
        "c": _bo("vorgeschlagen", [_seg("s1")], wer="eigen"),
        "d": _bo("vorgeschlagen", [_seg("s1")], wer="eigen"),
        "nur_eigen": _bo("offen", []),
    })
    fremd = Zustand(bestof={
        "a": _bo("vorgeschlagen", [_seg("s1")], wer="fremd"),
        "b": _bo("vorgeschlagen", [_seg("s1")], wer="fremd"),
        "c": _bo("vorgeschlagen", [_seg("s1")], wer="fremd"),
        "d": _bo("ungeeignet", [_seg("s1")], wer="fremd"),
        "nur_fremd": _bo("offen", []),
    })
    z = zusammenfuehren(eigen, fremd)
    assert {k: (v["status"], v.get("wer")) for k, v in z.bestof.items()} == {
        "a": ("vorgeschlagen", "fremd"), "b": ("verwendet", "eigen"), "c": ("vorgeschlagen", "eigen"),
        "d": ("ungeeignet", "fremd"), "nur_eigen": ("offen", None), "nur_fremd": ("offen", None),
    }


def test_merge_segment_verwendet_oder():
    eigen = Zustand(bestof={"a": _bo("verwendet", [_seg("s1", True), _seg("s2", False)])})
    fremd = Zustand(bestof={"a": _bo("vorgeschlagen", [_seg("s1", False), _seg("s2", True), _seg("s3", False)])})
    z = zusammenfuehren(eigen, fremd)
    assert {s["id"]: s["verwendet"] for s in z.bestof["a"]["segmente"]} == {"s1": True, "s2": True, "s3": False}


def test_merge_beide_richtungen():
    a = Zustand(bestof={"v": _bo("offen", [_seg("s1", True), _seg("s2")])})
    b = Zustand(bestof={"v": _bo("vorgeschlagen", [_seg("s2", True), _seg("s3")])})
    for x, y in ((a, b), (b, a)):
        e = zusammenfuehren(x, y).bestof["v"]
        assert e["status"] == "vorgeschlagen"
        assert {s["id"]: s["verwendet"] for s in e["segmente"]} == {"s1": True, "s2": True, "s3": False}


def test_bestof_fehlversuche_max_und_vollstaendiger_eintrag_gewinnt_bei_gleichstand():
    from clips.zustand import Zustand
    from clips.zustand_merge import zusammenfuehren

    stub = {"status": "offen", "fehlversuche": 2, "titel": "", "segmente": []}
    voll = {"status": "offen", "fehlversuche": 1, "titel": "T", "segmente": [{"id": "a", "verwendet": False}]}
    for eigen, fremd in ((stub, voll), (voll, stub)):
        e = zusammenfuehren(Zustand(bestof={"V": eigen}), Zustand(bestof={"V": fremd})).bestof["V"]
        assert e["fehlversuche"] == 2 and e["titel"] == "T" and len(e["segmente"]) == 1


def test_bestof_ohne_fehlversuche_bekommt_kein_feld():
    from clips.zustand import Zustand
    from clips.zustand_merge import zusammenfuehren

    e = zusammenfuehren(Zustand(bestof={"V": {"status": "offen", "segmente": []}}),
                        Zustand(bestof={"V": {"status": "offen", "segmente": []}})).bestof["V"]
    assert "fehlversuche" not in e
