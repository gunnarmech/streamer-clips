from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from clips import tokenablage, upload
from clips.config import Config
from clips.zustand import Zustand

JETZT = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def zustand(status="gemeldet", uploads=None) -> Zustand:
    return Zustand(
        clips={"c1": {"status": status, "titel": "Mein Clip", "asset_url": "https://x/c1.mp4"}},
        uploads=list(uploads or []),
    )


class Spuren:
    def __init__(self, fehler=None, stati=None):
        self.fehler = fehler
        self.stati = list(stati or [("SEND_TO_USER_INBOX", "")])
        self.uploads = []
        self.hinweise = []
        self.token_aufrufe = 0
        self.status_aufrufe = 0
        self.pausen = []

    def token_holen(self):
        self.token_aufrufe += 1
        return "zugriff"

    def laden(self, clip_id):
        return Path(f"{clip_id}.mp4")

    def upload(self, token, pfad):
        if self.fehler:
            raise self.fehler
        self.uploads.append((token, pfad))
        return f"pub-{pfad.stem}"

    def status(self, token, publish_id):
        self.status_aufrufe += 1
        ergebnis = self.stati.pop(0) if len(self.stati) > 1 else self.stati[0]
        if isinstance(ergebnis, Exception):
            raise ergebnis
        return ergebnis

    def hinweis(self, titel, text):
        self.hinweise.append(f"{titel} | {text}")

    def lauf(self, z, clip_id="c1", freigaben=None, jetzt=JETZT):
        return upload.lauf(
            clip_id, z, jetzt, Config(streamers=[]), self.token_holen, self.laden,
            self.upload, self.status, self.hinweis, self.pausen.append, freigaben,
        )


def test_normaler_upload():
    s = Spuren()
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "hochgeladen"
    assert z.uploads == [JETZT.isoformat()]
    assert s.uploads == [("zugriff", Path("c1.mp4"))]
    assert len(s.hinweise) == 1 and "Im TikTok-Postfach: Mein Clip" in s.hinweise[0]
    assert s.pausen == []


def test_publish_complete_zaehlt_als_postfach():
    s = Spuren(stati=[("PUBLISH_COMPLETE", "")])
    assert s.lauf(zustand()).clips["c1"]["status"] == "hochgeladen"


def test_wartet_bis_postfach():
    s = Spuren(stati=[("PROCESSING_UPLOAD", ""), ("PROCESSING_UPLOAD", ""), ("SEND_TO_USER_INBOX", "")])
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "hochgeladen"
    assert s.pausen == [10, 10]


def test_tiktok_failed_bleibt_gemeldet_und_zaehlt_nicht():
    s = Spuren(stati=[("FAILED", "file_format_check_failed")])
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "gemeldet"
    assert z.uploads == []
    assert "file_format_check_failed" in s.hinweise[0]
    assert "publish_id" not in z.clips["c1"]


def test_zeit_abgelaufen_verarbeitung():
    s = Spuren(stati=[("PROCESSING_UPLOAD", "")])
    z = s.lauf(zustand())
    eintrag = z.clips["c1"]
    assert eintrag["status"] == "verarbeitung"
    assert eintrag["publish_id"] == "pub-c1"
    assert z.uploads == [JETZT.isoformat()]
    assert "TikTok verarbeitet noch: Mein Clip" in s.hinweise[0]
    assert sum(s.pausen) == 120 and len(s.pausen) == 12
    assert s.status_aufrufe == 13


def test_statusfehler_gelten_als_offen():
    s = Spuren(stati=[RuntimeError("rate_limit_exceeded"), ("SEND_TO_USER_INBOX", "")])
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "hochgeladen"


def test_verarbeitung_blockiert_erneuten_upload():
    s = Spuren(stati=[("PROCESSING_UPLOAD", "")])
    z = zustand(status="verarbeitung")
    z.clips["c1"]["publish_id"] = "alt"
    z = s.lauf(z)
    assert s.uploads == []
    assert z.clips["c1"]["status"] == "verarbeitung"
    assert any("Schon unterwegs" in h for h in s.hinweise)


def test_nachpruefung_schliesst_ab_hochgeladen():
    z = zustand(status="verarbeitung", uploads=[JETZT.isoformat()])
    z.clips["c1"].update(publish_id="alt", upload_zeit=JETZT.isoformat())
    s = Spuren(stati=[("SEND_TO_USER_INBOX", "")])
    z = s.lauf(z, clip_id="nix")
    assert z.clips["c1"]["status"] == "hochgeladen"
    assert "publish_id" not in z.clips["c1"]
    assert z.uploads == [JETZT.isoformat()]
    assert any("Im TikTok-Postfach: Mein Clip" in h for h in s.hinweise)
    assert s.token_aufrufe == 1


def test_nachpruefung_failed_zurueck_auf_gemeldet():
    z = zustand(status="verarbeitung", uploads=[JETZT.isoformat()])
    z.clips["c1"].update(publish_id="alt", upload_zeit=JETZT.isoformat())
    s = Spuren(stati=[("FAILED", "spam_risk")])
    z = s.lauf(z, clip_id="nix")
    assert z.clips["c1"]["status"] == "gemeldet"
    assert z.uploads == []
    assert "spam_risk" in s.hinweise[0]


def test_nachpruefung_noch_offen_bleibt():
    z = zustand(status="verarbeitung")
    z.clips["c1"]["publish_id"] = "alt"
    s = Spuren(stati=[("PROCESSING_UPLOAD", "")])
    z = s.lauf(z, clip_id="nix")
    assert z.clips["c1"]["status"] == "verarbeitung"
    assert s.status_aufrufe == 1


def test_unbekannter_clip():
    s = Spuren()
    s.lauf(zustand(), clip_id="nix")
    assert s.uploads == [] and s.token_aufrufe == 0
    assert "Clip nicht gefunden" in s.hinweise[0]


def test_doppelt_getippt():
    s = Spuren()
    z = s.lauf(zustand())
    s.lauf(z)
    assert len(s.uploads) == 1
    assert len(z.uploads) == 1
    assert "Schon im Postfach" in s.hinweise[-1]


def test_limit():
    alt = [(JETZT - timedelta(hours=h)).isoformat() for h in (1, 2, 3, 4, 5)]
    s = Spuren()
    z = s.lauf(zustand(uploads=alt))
    assert s.uploads == [] and s.token_aufrufe == 0
    assert "Limit erreicht" in s.hinweise[0]
    # aeltester Upload 07:00 UTC + 24 h = 07:00 UTC am 01.12. = 08:00 Berlin
    assert "ab 08:00 wieder frei" in s.hinweise[0]
    assert z.clips["c1"]["status"] == "gemeldet"
    assert len(z.uploads) == 5


def test_alte_uploads_zaehlen_nicht():
    alt = [(JETZT - timedelta(hours=25 + h)).isoformat() for h in range(5)]
    s = Spuren()
    z = s.lauf(zustand(uploads=alt))
    assert z.clips["c1"]["status"] == "hochgeladen"


def test_upload_fehler_status_bleibt():
    s = Spuren(fehler=RuntimeError("spam_risk_too_many_pending_share: zu viele"))
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "gemeldet"
    assert z.uploads == []
    assert "spam_risk_too_many_pending_share" in s.hinweise[0]


def test_fehlender_asset_status_bleibt():
    z = zustand()
    z.clips["c1"]["asset_url"] = None

    class OhneLaden(Spuren):
        def laden(self, clip_id):
            raise RuntimeError("Keine Asset-URL")

    s = OhneLaden()
    z = s.lauf(z)
    assert z.clips["c1"]["status"] == "gemeldet" and "Keine Asset-URL" in s.hinweise[0]


# Marker (Freigaben)

def marker_anlegen(ordner, **zeiten):
    ordner.mkdir(parents=True, exist_ok=True)
    for name, zeit in zeiten.items():
        (ordner / name).write_text(zeit, encoding="utf-8")


def drei_clips() -> Zustand:
    return Zustand(clips={
        k: {"status": "gemeldet", "titel": f"Titel {k}", "asset_url": f"https://x/{k}.mp4"}
        for k in ("a", "b", "c")
    })


def test_drei_marker_ein_lauf_alle_verarbeitet(tmp_path):
    frei = tmp_path / "freigaben"
    marker_anlegen(frei, c="2026-11-30T10:03:00Z", a="2026-11-30T10:01:00Z", b="2026-11-30T10:02:00Z")
    s = Spuren()
    z = s.lauf(drei_clips(), clip_id="c", freigaben=frei)
    assert [k for k, e in z.clips.items() if e["status"] == "hochgeladen"] == ["a", "b", "c"]
    assert [p.stem for _, p in s.uploads] == ["a", "b", "c"]  # aelteste zuerst
    assert list(frei.iterdir()) == []
    assert len(z.uploads) == 3
    assert s.token_aufrufe == 1


def test_eigene_clip_id_ohne_marker_wird_verarbeitet(tmp_path):
    frei = tmp_path / "freigaben"
    marker_anlegen(frei, a="2026-11-30T10:01:00Z")
    s = Spuren()
    z = s.lauf(drei_clips(), clip_id="b", freigaben=frei)
    assert [p.stem for _, p in s.uploads] == ["a", "b"]
    assert z.clips["c"]["status"] == "gemeldet"


def test_marker_fehlender_ordner_ok(tmp_path):
    s = Spuren()
    s.lauf(drei_clips(), clip_id="a", freigaben=tmp_path / "freigaben")
    assert [p.stem for _, p in s.uploads] == ["a"]


def test_marker_unbekannt_oder_fertig_wird_geloescht(tmp_path):
    frei = tmp_path / "freigaben"
    marker_anlegen(frei, nix="2026-11-30T10:00:00Z", a="2026-11-30T10:01:00Z")
    z = drei_clips()
    z.clips["a"]["status"] = "hochgeladen"
    s = Spuren()
    s.lauf(z, clip_id="a", freigaben=frei)
    assert list(frei.iterdir()) == []
    assert s.uploads == []


def test_marker_bleiben_beim_limit_mit_sammelhinweis(tmp_path):
    frei = tmp_path / "freigaben"
    marker_anlegen(frei, a="2026-11-30T10:01:00Z", b="2026-11-30T10:02:00Z")
    alt = [(JETZT - timedelta(hours=h)).isoformat() for h in (1, 2, 3, 4, 5)]
    z = drei_clips()
    z.uploads = alt
    s = Spuren()
    s.lauf(z, clip_id="b", freigaben=frei)
    assert sorted(p.name for p in frei.iterdir()) == ["a", "b"]
    assert s.uploads == []
    assert len(s.hinweise) == 1
    assert "Limit erreicht" in s.hinweise[0] and "Titel a" in s.hinweise[0] and "Titel b" in s.hinweise[0]


def test_marker_nach_fehler_geloescht(tmp_path):
    frei = tmp_path / "freigaben"
    marker_anlegen(frei, a="2026-11-30T10:01:00Z")
    s = Spuren(fehler=RuntimeError("kaputt"))
    z = s.lauf(drei_clips(), clip_id="a", freigaben=frei)
    assert list(frei.iterdir()) == []
    assert z.clips["a"]["status"] == "gemeldet"


# token_holer

class FakeSession:
    def __init__(self, antworten):
        self.antworten = list(antworten)
        self.refresh_tokens = []

    def post(self, url, data=None, timeout=None):
        self.refresh_tokens.append(data["refresh_token"])
        antwort = self.antworten.pop(0)

        class R:
            status_code = 200 if antwort.get("access_token") else 400

            def json(self_inner):
                return antwort

        return R()


def umgebung(tmp_path):
    return {
        "ZUSTAND_DIR": str(tmp_path), "ZUSTAND_KEY": Fernet.generate_key().decode(),
        "TIKTOK_CLIENT_KEY": "k", "TIKTOK_CLIENT_SECRET": "s", "TIKTOK_REFRESH_START": "start-r",
    }


def test_token_holer_schreibt_neues_paar_zurueck(tmp_path):
    env = umgebung(tmp_path)
    tokenablage.schreiben({"refresh_token": "alt-r"}, tmp_path / "token.enc", env["ZUSTAND_KEY"])
    sitzung = FakeSession([{"access_token": "a1", "refresh_token": "neu-r"}])
    assert upload.token_holer(env, sitzung)() == "a1"
    assert sitzung.refresh_tokens == ["alt-r"]
    assert tokenablage.lesen(tmp_path / "token.enc", env["ZUSTAND_KEY"]) == {"refresh_token": "neu-r"}


def test_token_holer_erster_lauf_nutzt_start_token(tmp_path):
    env = umgebung(tmp_path)
    sitzung = FakeSession([{"access_token": "a1", "refresh_token": "neu-r"}])
    upload.token_holer(env, sitzung)()
    assert sitzung.refresh_tokens == ["start-r"]


def test_token_holer_fallback_auf_start_token(tmp_path):
    env = umgebung(tmp_path)
    tokenablage.schreiben({"refresh_token": "veraltet"}, tmp_path / "token.enc", env["ZUSTAND_KEY"])
    sitzung = FakeSession([
        {"error": "invalid_grant", "error_description": "abgelaufen"},
        {"access_token": "a2", "refresh_token": "frisch-r"},
    ])
    assert upload.token_holer(env, sitzung)() == "a2"
    assert sitzung.refresh_tokens == ["veraltet", "start-r"]
    assert tokenablage.lesen(tmp_path / "token.enc", env["ZUSTAND_KEY"]) == {"refresh_token": "frisch-r"}


def test_token_holer_beide_scheitern(tmp_path):
    env = umgebung(tmp_path)
    tokenablage.schreiben({"refresh_token": "veraltet"}, tmp_path / "token.enc", env["ZUSTAND_KEY"])
    sitzung = FakeSession([{"error": "invalid_grant"}, {"error": "invalid_grant"}])
    with pytest.raises(RuntimeError, match="invalid_grant"):
        upload.token_holer(env, sitzung)()
    assert tokenablage.lesen(tmp_path / "token.enc", env["ZUSTAND_KEY"]) == {"refresh_token": "veraltet"}


def test_token_holer_alter_refresh_bleibt_ohne_neuen(tmp_path):
    env = umgebung(tmp_path)
    tokenablage.schreiben({"refresh_token": "alt-r"}, tmp_path / "token.enc", env["ZUSTAND_KEY"])
    sitzung = FakeSession([{"access_token": "a3"}])
    assert upload.token_holer(env, sitzung)() == "a3"
    assert tokenablage.lesen(tmp_path / "token.enc", env["ZUSTAND_KEY"]) == {"refresh_token": "alt-r"}


def test_token_holer_anderer_schluessel_nutzt_start_token(tmp_path):
    env = umgebung(tmp_path)
    tokenablage.schreiben({"refresh_token": "x"}, tmp_path / "token.enc", Fernet.generate_key().decode())
    sitzung = FakeSession([{"access_token": "a4", "refresh_token": "r4"}])
    assert upload.token_holer(env, sitzung)() == "a4"
    assert sitzung.refresh_tokens == ["start-r"]


def test_upload_verworfen_wird_nicht_hochgeladen():
    s = Spuren()
    z = Zustand(clips={"r-x": {"status": "verworfen", "titel": "Top 5 X"}})
    s.lauf(z, clip_id="r-x")
    assert s.uploads == [] and s.token_aufrufe == 0
    assert s.hinweise == ["Verworfen | Top 5 X"]
