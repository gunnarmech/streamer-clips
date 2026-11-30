from datetime import datetime, timedelta, timezone
from pathlib import Path

from clips import upload
from clips.config import Config
from clips.zustand import Zustand

JETZT = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def zustand(status="gemeldet", uploads=None) -> Zustand:
    return Zustand(
        clips={"c1": {"status": status, "titel": "Mein Clip", "asset_url": "https://x/c1.mp4"}},
        uploads=list(uploads or []),
    )


class Spuren:
    def __init__(self, fehler=None):
        self.fehler = fehler
        self.uploads = []
        self.hinweise = []
        self.token_aufrufe = 0

    def token_holen(self):
        self.token_aufrufe += 1
        return "zugriff"

    def laden(self, clip_id):
        return Path(f"{clip_id}.mp4")

    def upload(self, token, pfad):
        if self.fehler:
            raise self.fehler
        self.uploads.append((token, pfad))
        return "pub1"

    def hinweis(self, titel, text):
        self.hinweise.append(f"{titel} | {text}")

    def lauf(self, z, clip_id="c1"):
        return upload.lauf(clip_id, z, JETZT, Config(streamers=[]), self.token_holen,
                           self.laden, self.upload, self.hinweis)


def test_normaler_upload():
    s = Spuren()
    z = s.lauf(zustand())
    assert z.clips["c1"]["status"] == "hochgeladen"
    assert z.uploads == [JETZT.isoformat()]
    assert s.uploads == [("zugriff", Path("c1.mp4"))]
    assert len(s.hinweise) == 1 and "Im TikTok-Postfach: Mein Clip" in s.hinweise[0]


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
    # aeltester Upload 11:00 UTC + 24 h = 07:00 UTC am 01.12. = 08:00 Berlin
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
